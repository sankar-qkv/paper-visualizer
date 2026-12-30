// What both browser tests do.
import { expect, type Page } from "@playwright/test";

export const PASSWORD = "correct horse battery";
export const READY = { timeout: 90_000 }; // for slow work

export async function register(page: Page, email: string) {
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Your papers" })).toBeVisible();
}

export const tab = (page: Page, name: string) =>
  page.getByRole("group", { name: "Learn from this paper" }).getByRole("button", { name }).click();

export async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("Reading the paper…")).toBeHidden(READY); // the first answer also loads the search models
}
