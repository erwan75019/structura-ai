import path from "node:path";

import { expect, test } from "@playwright/test";

const ELEMENT_NAME = "house - outer wall - house right front";
const evidenceDirectory = path.resolve(process.cwd(), "../docs/evidence");

test.describe("viewer visual evidence", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem("structura-theme", "dark"));
  });

  test("captures the desktop inspection workspace", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await expect(page.getByText("MODEL INDEXED")).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: new RegExp(ELEMENT_NAME) }).click();
    await expect(page.getByText("1AQAupaRP1txwK1AGiN61V").last()).toBeVisible();
    await page.screenshot({
      path: path.join(evidenceDirectory, "viewer-desktop-dark.png"),
      animations: "disabled",
    });
  });

  test("captures the mobile evidence drawer", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await expect(page.getByText("MODEL INDEXED")).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: "Model", exact: true }).click();
    await page.getByRole("button", { name: new RegExp(ELEMENT_NAME) }).click();
    await page.getByRole("button", { name: "Evidence", exact: true }).click();
    await expect(page.getByRole("complementary", { name: "IFC evidence inspector" })).toContainText(
      "1AQAupaRP1txwK1AGiN61V",
    );
    await page.screenshot({
      path: path.join(evidenceDirectory, "viewer-mobile-dark.png"),
      animations: "disabled",
    });
  });
});
