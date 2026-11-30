import { expect, test } from "@playwright/test";

const ELEMENT_NAME = "house - outer wall - house right front";

test.describe("STRUCTURA interactive BIM viewer", () => {
  test("loads the pinned buildingSMART GLB and preserves IFC evidence", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");

    await expect(page).toHaveTitle(/STRUCTURA AI/);
    await expect(page.getByLabel("Interactive 3D building model")).toBeVisible();
    await expect(page.getByText("MODEL INDEXED")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText("7 ELEMENTS")).toBeVisible();
    await expect(page.getByText("185 TRIANGLES")).toBeVisible();

    await page.getByRole("button", { name: new RegExp(ELEMENT_NAME) }).click();
    await expect(page.getByText("1AQAupaRP1txwK1AGiN61V").last()).toBeVisible();
    await expect(page.getByText("14.972 m²")).toBeVisible();
    await expect(page.getByText("1.269 m³")).toBeVisible();

    await page.getByRole("button", { name: "Quality" }).click();
    await expect(page.getByText("MODE · QUALITY")).toBeVisible();
    await page.getByText("Display", { exact: true }).click();
    await page.getByRole("slider").first().fill("0.55");
    await page.getByText("Section", { exact: true }).click();
    await page.getByRole("button", { name: "Enable plane" }).click();
    await page.getByLabel("Axis").selectOption("z");
    await expect(page.getByRole("button", { name: "Disable plane" })).toBeVisible();

    await page.getByRole("checkbox", { name: /00 groundfloor/ }).uncheck();
    await page.getByRole("button", { name: /Hide all/ }).click();
    await expect(page.getByText("All storeys are hidden.")).toBeVisible();
    await page.getByRole("button", { name: /Show all/ }).click();
    await expect(page.getByText("All storeys are hidden.")).toBeHidden();
  });

  test("keeps the inspection workflow usable on a narrow viewport", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await expect(page.getByText("MODEL INDEXED")).toBeVisible({ timeout: 20_000 });

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(hasHorizontalOverflow).toBe(false);

    await page.getByRole("button", { name: "Model", exact: true }).click();
    await expect(page.getByRole("complementary", { name: "Model navigator" })).toBeVisible();
    await page.getByRole("button", { name: new RegExp(ELEMENT_NAME) }).click();
    await page.getByRole("button", { name: "Evidence", exact: true }).click();
    await expect(page.getByLabel("IFC evidence inspector")).toContainText(
      "1AQAupaRP1txwK1AGiN61V",
    );
  });

  test("shows stable loading and sanitized service-error states", async ({ page }) => {
    await page.route("**/models/building-architecture.mesh.json", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 350));
      await route.continue();
    });
    await page.goto("/");
    await expect(page.getByText("Preparing federated model")).toBeVisible();
    await expect(page.getByText("MODEL INDEXED")).toBeVisible({ timeout: 20_000 });

    await page.goto("/?revision=d9428888-122b-4a35-9ba0-7a5f71be0746");
    const alert = page.locator(".model-error");
    await expect(alert).toContainText(/HTTP 404|STRUCTURA API is unavailable/, {
      timeout: 20_000,
    });
    await expect(alert).not.toContainText("127.0.0.1");
    await expect(page.getByRole("button", { name: /Retry/ })).toBeVisible();
    await expect(page.getByRole("button", { name: "Open reference" })).toBeVisible();
  });
});
