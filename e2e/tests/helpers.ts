import { expect, Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

type ConsoleError = { type: string; text: string };
type FailedRequest = { url: string; status: number; method: string };
type Diagnostics = {
  consoleErrors: ConsoleError[];
  failedRequests: FailedRequest[];
};

const diagnosticsByPage = new WeakMap<Page, Diagnostics>();

export function attachDiagnostics(page: Page): Diagnostics {
  const consoleErrors: ConsoleError[] = [];
  const failedRequests: FailedRequest[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push({ type: message.type(), text: message.text() });
    }
  });
  page.on("response", (response) => {
    if (response.status() >= 400) {
      failedRequests.push({
        url: response.url(),
        status: response.status(),
        method: response.request().method(),
      });
    }
  });
  page.on("requestfailed", (request) => {
    failedRequests.push({ url: request.url(), status: 0, method: request.method() });
  });
  const diagnostics = { consoleErrors, failedRequests };
  diagnosticsByPage.set(page, diagnostics);
  return diagnostics;
}

export function getDiagnostics(page: Page): Diagnostics | undefined {
  return diagnosticsByPage.get(page);
}

export async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel(/email/i).fill(email);
  await page.getByLabel(/password/i).fill(password);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/(chat|projects|documents)/);
}

export async function logout(page: Page) {
  await page.getByRole("button", { name: /log out|logout/i }).click();
  await expect(page).toHaveURL(/\/login/);
}

export async function saveDiagnostics(
  name: string,
  diagnostics: Diagnostics,
) {
  await mkdir("diagnostics", { recursive: true });
  await writeFile(
    path.join("diagnostics", `${name}.json`),
    JSON.stringify(diagnostics, null, 2),
  );
}
