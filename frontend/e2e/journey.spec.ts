import { type Browser, expect, type Page, test } from "@playwright/test";

import { FAILS_ONCE } from "./fake-gemini.mjs";
import { makePaper } from "./paper.mjs";

const PASSWORD = "correct horse battery";
const NEW_PASSWORD = "a completely new password";
const READY = { timeout: 90_000 }; // for slow work
const VIDEO = { timeout: 150_000 };

test("from a new account to a finished animation", async ({ page, browser }) => {
  const crashes: string[] = [];
  page.on("pageerror", (error) => crashes.push(error.message));

  await test.step("create an account", () => register(page, "asha@example.com"));

  await test.step("a file that only looks like a PDF is refused", async () => {
    await page.locator("#pdf").setInputFiles({ name: "notes.pdf", mimeType: "application/pdf", buffer: Buffer.from("Hello") });
    await expect(page.getByText("This file is not a PDF")).toBeVisible();
    await expect(page.getByText("No papers yet.")).toBeVisible();
  });

  await test.step("add a paper, and wait until it is read", async () => {
    await page.locator("#pdf").setInputFiles({ name: "Fruit sorter.pdf", mimeType: "application/pdf", buffer: makePaper() });
    await expect(page.getByText("Ready", { exact: true })).toBeVisible(READY);
    await page.getByRole("link", { name: "Fruit sorter" }).click();
    await expect(page.getByRole("img", { name: "Page 1" })).toBeVisible();
  });
  const paper = new URL(page.url()).pathname;

  await test.step("ask a question, and see the source in the paper", async () => {
    await tab(page, "Chat");
    await ask(page, "What does softmax do?");
    await expect(page.getByText("Softmax turns raw scores into shares.")).toBeVisible();
    await page.getByRole("button", { name: "Show source 1 in the paper" }).click();
    // The quote runs over two lines of page 2, so there are two yellow marks.
    const marks = page.locator('[data-page="2"] .bg-highlight');
    await expect(marks).toHaveCount(2);
    await expect(marks.first()).toBeInViewport();
  });

  await test.step("ask a follow-up, and something that is not in the paper", async () => {
    await ask(page, "Why is it needed?");
    await expect(page.getByText("Understood as: Why does the machine need softmax?")).toBeVisible();
    await ask(page, "How do I bake a cake?");
    await expect(page.getByText("This paper does not seem to answer that question.")).toBeVisible();
  });

  await test.step("make the overview", async () => {
    await tab(page, "Overview");
    await page.getByRole("button", { name: "Make the overview" }).click();
    await expect(page.getByText("It sorted 94 of 100 fruits correctly.")).toBeVisible(READY);
  });

  await test.step("a lesson fails, and trying again works", async () => {
    await page.getByRole("button", { name: `Explain ${FAILS_ONCE}` }).click();
    await expect(page.getByText("The lesson could not be written.")).toBeVisible(READY);
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("heading", { name: "Shares come out" })).toBeVisible(READY);
    await expect(page.locator(".katex").first()).toBeVisible();
  });

  const video = page.locator("video");
  await test.step("make the animation, play it and jump in it", async () => {
    await page.getByRole("button", { name: "Make the animation" }).click();
    await expect(video).toBeVisible(VIDEO);
    const jumped = await video.evaluate(async (element: HTMLVideoElement) => {
      element.muted = true;
      await element.play();
      element.pause();
      const target = element.duration * 0.8;
      const done = new Promise((resolve) => element.addEventListener("seeked", resolve, { once: true }));
      element.currentTime = target;
      await done;
      return element.duration > 1 && Math.abs(element.currentTime - target) < 0.5;
    });
    expect(jumped).toBe(true);
  });
  const videoAddress = (await video.getAttribute("src"))!;

  await test.step("everything is still there after a reload", async () => {
    await page.reload();
    await expect(page.getByText("It sorted 94 of 100 fruits correctly.")).toBeVisible();
    await tab(page, "Chat");
    await expect(page.getByText("Understood as: Why does the machine need softmax?")).toBeVisible();
    await tab(page, "Lessons");
    await page.getByRole("button", { name: FAILS_ONCE }).click();
    await expect(video).toBeVisible();
  });

  await test.step("another person sees none of it", () => cannotSee(browser, paper, videoAddress));

  await test.step("delete the paper, and its video is gone too", async () => {
    await page.goto("/");
    await page.getByRole("button", { name: "Delete Fruit sorter" }).click();
    await page.getByRole("button", { name: "Delete paper" }).click();
    await expect(page.getByText("No papers yet.")).toBeVisible();
    expect((await page.request.get(videoAddress)).status()).toBe(404);
  });

  await test.step("change the password, and sign in with the new one", async () => {
    await page.getByRole("link", { name: "Account", exact: true }).click();
    await page.getByLabel("Current password").fill("not my password");
    await page.getByLabel("New password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText("The password is not right")).toBeVisible();
    await page.getByLabel("Current password").fill(PASSWORD);
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText("Your password is changed.")).toBeVisible();
    await page.getByRole("button", { name: "Sign out everywhere" }).click();
    await signIn(page, NEW_PASSWORD);
    await expect(page.getByRole("heading", { name: "Your papers" })).toBeVisible();
  });

  await test.step("sign out", async () => {
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await page.goto("/");
    await expect(page).toHaveURL(/\/login$/);
  });

  await test.step("delete the account, and it is really gone", async () => {
    await signIn(page, NEW_PASSWORD);
    await page.getByRole("link", { name: "Account", exact: true }).click();
    await page.getByLabel("Your password, to confirm").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Delete my account" }).click();
    await signIn(page, NEW_PASSWORD);
    await expect(page.getByText("Incorrect email or password")).toBeVisible();
  });

  expect(crashes, "errors in the page").toEqual([]);
});

async function register(page: Page, email: string) {
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Your papers" })).toBeVisible();
}

async function signIn(page: Page, password: string) {
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByLabel("Email").fill("asha@example.com");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

const tab = (page: Page, name: string) =>
  page.getByRole("group", { name: "Learn from this paper" }).getByRole("button", { name }).click();

async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("Reading the paper…")).toBeHidden(READY); // the first answer also loads the search models
}

async function cannotSee(browser: Browser, paper: string, video: string) {
  const ben = await browser.newContext();
  const page = await ben.newPage();
  await register(page, "ben@example.com");
  await expect(page.getByText("No papers yet.")).toBeVisible();
  await page.goto(paper);
  await expect(page.getByRole("heading", { name: "There is nothing here" })).toBeVisible();
  for (const address of [`/api/documents/${paper.split("/").pop()}/file`, video]) {
    expect((await page.request.get(address)).status()).toBe(404);
  }
  await ben.close();
}
