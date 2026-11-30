"""Pure ASGI middleware for request identity and upload body limits."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")


class _BodyLimitExceeded(Exception):
    """Internal control signal raised before multipart parsing completes."""


class RequestContextMiddleware:
    """Assign request IDs and cap raw multipart upload bodies."""

    def __init__(self, app: ASGIApp, *, maximum_upload_request_bytes: int) -> None:
        self._app = app
        self._maximum_bytes = maximum_upload_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = _request_id(scope)
        scope.setdefault("state", {})["request_id"] = request_id
        upload_request = scope["method"] == "POST" and scope["path"].endswith("/revisions")
        if upload_request and _content_length(scope) > self._maximum_bytes:
            await _send_too_large(send, request_id, self._maximum_bytes)
            return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if upload_request and message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self._maximum_bytes:
                    raise _BodyLimitExceeded
            return message

        async def identified_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self._app(scope, limited_receive, identified_send)
        except _BodyLimitExceeded:
            if not response_started:
                await _send_too_large(send, request_id, self._maximum_bytes)


def _request_id(scope: Scope) -> str:
    """Use a safe caller identifier or generate a new opaque UUID."""
    for key, value in scope.get("headers", []):
        if key.lower() != b"x-request-id":
            continue
        decoded = value.decode("ascii", errors="ignore")
        if _REQUEST_ID_PATTERN.fullmatch(decoded) is not None:
            return decoded
    return str(uuid4())


def _content_length(scope: Scope) -> int:
    """Return a valid non-negative content length or zero when absent."""
    for key, value in scope.get("headers", []):
        if key.lower() == b"content-length":
            try:
                return max(0, int(value))
            except ValueError:
                return 0
    return 0


async def _send_too_large(send: Send, request_id: str, maximum_bytes: int) -> None:
    """Emit the standard error envelope without invoking multipart parsing."""
    body = json.dumps(
        {
            "error": {
                "code": "request_too_large",
                "message": "Upload request exceeds the configured body limit",
                "request_id": request_id,
                "details": {"maximum_request_bytes": maximum_bytes},
            }
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"x-request-id", request_id.encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
