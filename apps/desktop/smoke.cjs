const { readFileSync } = require("node:fs");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { _electron } = require("playwright-core");

const [, , executablePath, profile, expectedVersion, stage] = process.argv;
const taskTitle = "Verify retained desktop task";
const companyName = "Desktop smoke company";
const attachmentBody = "QueviFlow desktop attachment\n\u041f\u0440\u043e\u0432\u0435\u0440\u043a\u0430";

async function request(page, route, payload, attachment, filename = "desktop-smoke.txt") {
  const result = await page.evaluate(async ({ route, payload, attachment, filename }) => {
    const headers = { "X-Auth-Token": localStorage.getItem("queflow_token") || "" };
    let body;
    if (attachment) {
      body = new FormData();
      body.append("file", new File([attachment], filename, { type: "text/plain" }));
    } else if (payload) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(payload);
    }
    const response = await fetch(`/api${route}`, { method: body ? "POST" : "GET", headers, body });
    return { status: response.status, text: await response.text() };
  }, { route, payload, attachment, filename });
  assert.ok(result.status >= 200 && result.status < 300, `${route}: ${result.status} ${result.text}`);
  try {
    return JSON.parse(result.text);
  } catch {
    return result.text;
  }
}

async function open(callback) {
  const desktop = await _electron.launch({
    executablePath, args: [`--user-data-dir=${profile}`], timeout: 60_000,
  });
  try {
    assert.equal(await desktop.evaluate(({ app }) => app.getVersion()), expectedVersion);
    assert.equal(await desktop.evaluate(({ app }) => app.isPackaged), true);
    const page = await desktop.firstWindow({ timeout: 95_000 });
    page.on("pageerror", error => console.error("Renderer error:", error));
    page.on("console", message => {
      if (message.type() === "error") console.error("Renderer console:", message.text());
    });
    await callback(page);
  } finally {
    await desktop.close();
  }
}

async function create() {
  await open(async page => {
    await page.waitForURL("queflow://app/auth");
    await page.getByRole("button", { name: "EN", exact: true }).click();
    assert.equal((await request(page, "/health/db")).database, "reachable");
    await page.getByRole("group", { name: "Sign in or sign up" })
      .getByRole("button", { name: "Create workspace" }).click();
    await page.getByLabel("Workspace name").fill("Desktop smoke workspace");
    await page.getByLabel("Your display name").fill("Smoke tester");
    await page.getByLabel("Email").fill("queflow-smoke@example.com");
    await page.getByLabel("Password").fill("desktop-smoke-only-password");
    await page.locator("form").getByRole("button", { name: "Create workspace" }).click();
    await page.waitForURL("**/board");

    const [product] = await request(page, "/products");
    const company = await request(page, "/companies", { name: companyName });
    const task = await request(page, "/tasks", {
      product_id: product.id,
      type_key: "new_section",
      title: taskTitle,
      company_id: company.id,
      custom_fields: { section_name: "Files", rationale: "Verify storage", behavior: "Keep the file" },
    });
    await request(page, `/tasks/${task.id}/attachments`, null, attachmentBody);
    await page.reload();
    await page.getByText(taskTitle, { exact: true }).first().waitFor();
    await page.getByRole("button", { name: "RU", exact: true }).click();
    assert.equal(await page.evaluate(() => localStorage.getItem("queflow_lang")), "ru");
  });
}

async function verify() {
  await open(async page => {
    await page.waitForURL("**/board");
    await page.getByText(taskTitle, { exact: true }).first().waitFor();
    assert.equal(await page.evaluate(() => localStorage.getItem("queflow_lang")), "ru");
    const companies = await request(page, "/companies");
    assert.ok(companies.some(company => company.name === companyName));
    const tasks = await request(page, "/tasks");
    const task = tasks.find(candidate => candidate.title === taskTitle);
    assert.ok(task);
    const [file] = await request(page, `/tasks/${task.id}/attachments`);
    const download = await request(page, `/tasks/${task.id}/attachments/${file.id}/download`);
    assert.equal(download, attachmentBody);
    console.log(`Verified ${expectedVersion}: login, language, task, CRM and attached file.`);
    if (stage === "verify") {
      const library = `/products/${task.product_id}/context-documents`;
      const filename = "desktop-smoke-project-source.txt";
      const document = await request(page, library, null, attachmentBody, filename);
      const documents = await request(page, library);
      assert.ok(documents.some(entry => entry.id === document.id));
      assert.equal(await request(page, `${library}/${document.id}/download`), attachmentBody);
      const plan = await request(page, "/github/connection");
      assert.equal(plan.licensed, false);
      assert.equal(plan.login, null);
      await page.goto("queflow://app/context");
      await page.waitForURL("**/context");
      await page.getByText(filename, { exact: true }).waitFor();
      console.log("Verified project context, document upload and download, and GitHub plan state.");
    }
  });
}

async function main() {
  if (!executablePath || !profile || !expectedVersion || !["seed", "verify"].includes(stage)) {
    throw new Error("Usage: node smoke.cjs executable profile version seed|verify");
  }
  if (stage === "seed") await create();
  await verify();
}

const deadline = setTimeout(() => {
  console.error("Desktop smoke test timed out");
  try {
    console.error(readFileSync(path.join(profile, "backend.log"), "utf8"));
  } catch {
    // The backend may not have reached startup.
  }
  process.exit(1);
}, 150_000);
deadline.unref();

main().catch(async error => {
  console.error(error);
  try {
    console.error(await fs.readFile(path.join(profile, "backend.log"), "utf8"));
  } catch {
    // The backend may not have reached startup.
  }
  process.exitCode = 1;
});
