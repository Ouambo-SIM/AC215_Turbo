// EverFit.ai browser tests: sign-in, database connection, demo model and upload rules.
// They use the fake API (tests/fakeApi.js); no real server, database or credentials.
const { test, expect } = require("@playwright/test");
const { installFakeApi, modelFile } = require("./fakeApi");

const SECRET_KEY = "super-secret-supabase-key-123456";

async function signIn(page, email = "presenter@example.edu", password = "a long enough password") {
  await page.fill("#loginEmail", email);
  await page.fill("#loginPassword", password);
  await page.click("#loginBtn");
}

async function connectDb(page, { url = "https://abcdefghijklmnopqrst.supabase.co", key = SECRET_KEY, table } = {}) {
  await page.click("#connectDbBtn");
  await page.fill("#dbUrl", url);
  await page.fill("#dbKey", key);
  if (table !== undefined) await page.fill("#dbTable", table);
  await page.click("#submitDbBtn");
}

test.describe("branding", () => {
  test("is called EverFit.ai", async ({ page }) => {
    await installFakeApi(page);
    await page.goto("/index.html");

    await expect(page).toHaveTitle(/EverFit\.ai/);
    await expect(page.locator(".sidebar .logo-area")).toHaveText("EverFit.ai");
    expect(await page.content()).not.toContain("Turbo");
  });
});

test.describe("sign-in", () => {
  test("visitors without a session see only the sign-in screen", async ({ page }) => {
    await installFakeApi(page, { signedIn: false });
    await page.goto("/index.html");

    await expect(page.locator("#loginScreen")).toBeVisible();
    await expect(page.locator("#loginPassword")).toHaveAttribute("type", "password");
    await expect(page.locator("#loginError")).toBeHidden();
  });

  test("signing in opens the dashboard with the user's email", async ({ page }) => {
    const { calls } = await installFakeApi(page, { signedIn: false });
    await page.goto("/index.html");
    await signIn(page);

    await expect(page.locator("#loginScreen")).toBeHidden();
    await expect(page.locator("#userEmail")).toHaveText("presenter@example.edu");
    await expect(page.locator("#userRole")).toHaveText("Trusted presenter");
    const login = calls.find((c) => c.path === "/auth/login");
    expect(login.body).toEqual({ email: "presenter@example.edu", password: "a long enough password" });
    await expect(page.locator("#loginPassword")).toHaveValue("");
  });

  test("a wrong password shows the server's message", async ({ page }) => {
    await installFakeApi(page, { signedIn: false, loginError: { status: 401, detail: "Invalid email or password." } });
    await page.goto("/index.html");
    await signIn(page);

    await expect(page.locator("#loginError")).toHaveText("Invalid email or password.");
    await expect(page.locator("#loginScreen")).toBeVisible();
  });

  test("empty fields are caught before calling the server", async ({ page }) => {
    const { calls } = await installFakeApi(page, { signedIn: false });
    await page.goto("/index.html");
    await page.click("#loginBtn");

    await expect(page.locator("#loginError")).toContainText("Enter your email and password");
    expect(calls.some((c) => c.path === "/auth/login")).toBe(false);
  });

  test("signing out returns to the sign-in screen", async ({ page }) => {
    await installFakeApi(page);
    await page.goto("/index.html");
    await page.click("#logoutBtn");

    await expect(page.locator("#loginScreen")).toBeVisible();
  });

  test("every API request carries the anti-forgery header", async ({ page }) => {
    const seen = [];
    await installFakeApi(page);
    page.on("request", (r) => { if (r.url().includes("/api/")) seen.push(r.headers()["x-everfit-request"]); });
    await page.goto("/index.html");
    await expect(page.locator("#userEmail")).toHaveText("presenter@example.edu");

    expect(seen.length).toBeGreaterThan(0);
    expect(seen.every((h) => h === "1")).toBe(true);
  });
});

test.describe("database connection", () => {
  test("model selection is blocked until a database is connected", async ({ page }) => {
    const { calls } = await installFakeApi(page, { connected: false });
    await page.goto("/index.html");
    await expect(page.locator("#dbStatusText")).toHaveText("Not connected");
    await expect(page.locator("#emptyTitle")).toHaveText("Connect your database to start");

    await page.click("#openUploadModalBtn");

    await expect(page.locator("#toastWrap")).toContainText("Connect your database first.");
    await expect(page.locator("#dbModal")).toHaveClass(/active/);
    await expect(page.locator("#uploadModal")).not.toHaveClass(/active/);
    expect(calls.some((c) => c.path === "/models/upload" || c.path === "/evaluations")).toBe(false);
  });

  test("the connection form masks the key and defaults the table", async ({ page }) => {
    await installFakeApi(page, { connected: false });
    await page.goto("/index.html");
    await page.click("#connectDbBtn");

    await expect(page.locator("#dbKey")).toHaveAttribute("type", "password");
    await expect(page.locator("#dbTable")).toHaveValue("Drift_Dataset");
  });

  test("shows a loading state, then the connection status", async ({ page }) => {
    const { calls } = await installFakeApi(page, { connected: false });

    let releaseConnection;
    const connectionGate = new Promise(resolve => {
      releaseConnection = resolve;
    });

    await page.route("**/api/connection", async route => {
      if (route.request().method() === "POST") {
        await connectionGate;
      }
      await route.fallback();
    });

    await page.goto("/index.html");

    try {
      await connectDb(page, { table: "My_Table" });
      await expect(page.locator("#submitDbBtn")).toContainText("Connecting");
      await expect(page.locator("#submitDbBtn")).toBeDisabled();
    } finally {
      releaseConnection();
    }

    await expect(page.locator("#dbStatusText")).toHaveText("Connected");
    await expect(page.locator("#dbStatusDetail")).toHaveText("abcdefghijklmnopqrst.supabase.co · My_Table");
    await expect(page.locator("#dbModal")).not.toHaveClass(/active/);
    await expect(page.locator("#emptyTitle")).toHaveText("Choose a model to start");
    expect(calls.find(c => c.path === "/connection").body.table).toBe("My_Table");
  });

  test("a failed connection shows the reason and never displays the key", async ({ page }) => {
    await installFakeApi(page, { connected: false, connectError: { status: 400, detail: "Supabase rejected the API key." } });
    await page.goto("/index.html");
    await connectDb(page);

    await expect(page.locator("#dbFeedback")).toContainText("Supabase rejected the API key.");
    await expect(page.locator("#dbStatusText")).toHaveText("Not connected");
    expect(await page.locator("body").innerText()).not.toContain(SECRET_KEY);
  });

  test("required fields are checked in the browser", async ({ page }) => {
    const { calls } = await installFakeApi(page, { connected: false });
    await page.goto("/index.html");
    await page.click("#connectDbBtn");
    await page.click("#submitDbBtn");

    await expect(page.locator("#dbFeedback")).toContainText("Enter the Supabase URL and API key");
    expect(calls.some((c) => c.path === "/connection")).toBe(false);
  });

  test("users can change and disconnect their database", async ({ page }) => {
    const { calls } = await installFakeApi(page);
    await page.goto("/index.html");
    await expect(page.locator("#connectDbBtn")).toContainText("Change database");
    await page.click("#connectDbBtn");
    await expect(page.locator("#dbCurrent")).toContainText("Drift_Dataset");
    await expect(page.locator("#dbKey")).toHaveValue("");           // the key is never shown again

    await page.click("#disconnectDbBtn");

    await expect(page.locator("#dbStatusText")).toHaveText("Not connected");
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/connection")).toBe(true);
  });
});

test.describe("models", () => {
  test("the demo model can be evaluated without uploading anything", async ({ page }) => {
    const { calls } = await installFakeApi(page);
    await page.goto("/index.html");
    await page.click("#openUploadModalBtn");
    await page.click("#useDemoBtn");

    await expect(page.locator("#evaluationView")).toBeVisible();
    const paths = calls.map((c) => c.path);
    expect(paths.indexOf("/models/demo")).toBeLessThan(paths.indexOf("/evaluations"));
    expect(paths).not.toContain("/models/upload");
  });

  test("presenters who are not trusted cannot upload pickle files", async ({ page }) => {
    await installFakeApi(page, { trusted: false });
    await page.goto("/index.html");
    await page.click("#openUploadModalBtn");

    await expect(page.locator("#uploadSection")).toBeHidden();
    await expect(page.locator("#submitUploadBtn")).toBeHidden();
    await expect(page.locator("#uploadRestricted")).toBeVisible();
    await expect(page.locator("#useDemoBtn")).toBeVisible();
  });

  test("trusted presenters can still upload a model file", async ({ page }) => {
    const { calls } = await installFakeApi(page);
    await page.goto("/index.html");
    await page.click("#openUploadModalBtn");
    await page.setInputFiles("#fileInput", modelFile());
    await page.click("#submitUploadBtn");

    await expect(page.locator("#evaluationView")).toBeVisible();
    expect(calls.map((c) => c.path)).toContain("/models/upload");
  });

  test("an expired session during work returns to sign-in", async ({ page }) => {
    const { session } = await installFakeApi(page);
    await page.goto("/index.html");
    await expect(page.locator("#userEmail")).toHaveText("presenter@example.edu");
    session.signedIn = false;
    await page.click("#openUploadModalBtn");
    await page.click("#useDemoBtn");

    await expect(page.locator("#loginScreen")).toBeVisible();
    await expect(page.locator("#loginError")).toContainText("session ended");
  });
});

test.describe("runs kept on the server", () => {
  test("a run in progress is picked up again after a reload", async ({ page }) => {
    const { calls } = await installFakeApi(page, { activeJob: { job_id: "job-eval", kind: "evaluation" }, jobPolls: 1 });
    await page.goto("/index.html");

    await expect(page.locator("#loadingTitle")).toHaveText("Evaluation in progress…");
    await expect(page.locator("#evaluationView")).toBeVisible({ timeout: 10_000 });
    await expect(page.locator("#execSummary")).toContainText("Drift found");
    expect(calls.some((c) => c.path === "/evaluations")).toBe(false);      // not started twice
  });

  test("a run whose worker stopped is reported, not left spinning", async ({ page }) => {
    await installFakeApi(page, { activeJob: { job_id: "job-failed", kind: "evaluation" } });
    await page.goto("/index.html");

    await expect(page.locator("#toastWrap")).toContainText("stopped reporting progress");
    await expect(page.locator("#emptyState")).toBeVisible();
  });
});
