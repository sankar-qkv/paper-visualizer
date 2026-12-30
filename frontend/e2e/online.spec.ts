import { spawnSync } from "node:child_process";

import { expect, test } from "@playwright/test";

import { makePaper } from "./paper.mjs";
import { ask, READY, register, tab } from "./steps";

test("online: no workers, and a demo for everybody", async ({ page, browser }) => {
  const crashes: string[] = [];
  page.on("pageerror", (error) => crashes.push(error.message));

  await test.step("a new person adds a paper, and it is read without a worker", async () => {
    await register(page, "asha@example.com");
    await expect(page.getByText("Up to 4 MB.")).toBeVisible();
    await page.locator("#pdf").setInputFiles({ name: "Big.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(5 * 1024 * 1024) });
    await expect(page.getByText("The limit is 4 MB.")).toBeVisible();
    await page.locator("#pdf").setInputFiles({ name: "Fruit sorter.pdf", mimeType: "application/pdf", buffer: makePaper() });
    await expect(page.getByText("Ready", { exact: true })).toBeVisible(READY);
    await page.getByRole("link", { name: "Fruit sorter" }).click();
  });

  await test.step("the overview and a lesson, without a button for a video", async () => {
    await page.getByRole("button", { name: "Make the overview" }).click();
    await expect(page.getByText("It sorted 94 of 100 fruits correctly.")).toBeVisible(READY);
    await tab(page, "Lessons");
    await page.getByLabel("What should be explained?").fill("Softmax");
    await page.getByRole("button", { name: "Explain", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Shares come out" })).toBeVisible(READY);
    await expect(page.getByRole("button", { name: "Make the animation" })).toHaveCount(0);
  });

  await test.step("in Germany, nothing new goes to Gemini", async () => {
    const id = new URL(page.url()).pathname.split("/").pop();
    const { origin } = new URL(page.url());
    const reply = await page.request.post(`/api/documents/${id}/analysis`, {
      headers: { "x-vercel-ip-country": "DE", origin },
    });
    expect(reply.status()).toBe(451);
  });

  // In the real demo, the owner prepares the papers. Here, Asha's become the demo.
  const change = "UPDATE users SET email = 'demo@example.com' WHERE email = 'asha@example.com'";
  const done = spawnSync("docker", ["exec", "papermotion-journey-db", "psql", "-U", "journey", "-d", "journey", "-c", change]);
  expect(done.status).toBe(0);

  await test.step("a visitor tries the demo", async () => {
    const visitor = await (await browser.newContext()).newPage();
    visitor.on("pageerror", (error) => crashes.push(error.message));
    await visitor.goto("/login");
    await visitor.screenshot({ path: "e2e/results/demo-login.png" });
    await visitor.getByRole("button", { name: "Try the demo" }).click();
    await expect(visitor.getByRole("heading", { name: "Papers in the demo" })).toBeVisible();
    await visitor.screenshot({ path: "e2e/results/demo-library.png" });
    for (const name of ["Rename Fruit sorter", "Delete Fruit sorter", "Import"]) {
      await expect(visitor.getByRole("button", { name })).toHaveCount(0);
    }
    await visitor.getByRole("link", { name: "Open the paper" }).click();
    await expect(visitor.getByText("It sorted 94 of 100 fruits correctly.")).toBeVisible();
    await expect(visitor.getByRole("button", { name: "Make it again" })).toHaveCount(0);

    await tab(visitor, "Lessons");
    await visitor.getByRole("button", { name: "Softmax" }).click();
    await expect(visitor.getByRole("heading", { name: "Shares come out" })).toBeVisible();
    await expect(visitor.getByRole("button", { name: "Delete" })).toHaveCount(0);

    await tab(visitor, "Chat");
    await ask(visitor, "What does softmax do?");
    await expect(visitor.getByText("Softmax turns raw scores into shares.")).toBeVisible();
    await visitor.getByRole("button", { name: "Show source 1 in the paper" }).click();
    await expect(visitor.locator('[data-page="2"] .bg-highlight').first()).toBeInViewport();
    await visitor.screenshot({ path: "e2e/results/demo-chat.png" });

    await visitor.reload();
    await tab(visitor, "Chat");
    await expect(visitor.getByText("Softmax turns raw scores into shares.")).toHaveCount(0); // nothing was saved
    await visitor.getByRole("link", { name: "Create an account" }).click();
    await expect(visitor.getByRole("heading", { name: "Create an account" })).toBeVisible();
  });

  expect(crashes, "errors in the page").toEqual([]);
});
