// Unit tests: the small helper functions inside the dashboard's JavaScript (js/), one at a time.
// They run in a real browser page, so they test the exact code the dashboard ships with.
const { test, expect } = require("@playwright/test");

test.beforeEach(async ({ page }) => {
  await page.goto("/index.html");
});

test.describe("esc (HTML escaping)", () => {
  test("escapes characters that could inject HTML", async ({ page }) => {
    const out = await page.evaluate(() => esc(`<b class="x">Tom & 'Jerry'</b>`));
    expect(out).toBe("&lt;b class=&quot;x&quot;&gt;Tom &amp; &#39;Jerry&#39;&lt;/b&gt;");
  });

  test("turns null and undefined into an empty string", async ({ page }) => {
    expect(await page.evaluate(() => [esc(null), esc(undefined)])).toEqual(["", ""]);
  });
});

test.describe("words (readable labels)", () => {
  test("turns snake_case into a sentence", async ({ page }) => {
    expect(await page.evaluate(() => words("DATA_DRIFT_FOUND"))).toBe("Data drift found");
  });

  test("handles missing values", async ({ page }) => {
    expect(await page.evaluate(() => words(undefined))).toBe("");
  });
});

test.describe("actionClass (badge colour)", () => {
  test("maps agent actions to a colour class", async ({ page }) => {
    const out = await page.evaluate(() =>
      ["NO_ACTION", "RUN_EXPERIMENT", "REQUEST_REVIEW", "ESCALATE", "something_else", null].map(actionClass));
    expect(out).toEqual(["good", "act", "warn", "bad", "", ""]);
  });
});

test.describe("fmt (number display)", () => {
  test("uses 3 decimals below 1 and 2 decimals otherwise", async ({ page }) => {
    expect(await page.evaluate(() => [fmt(0.1234), fmt(12.5), fmt(3), fmt(-0.5)])).toEqual(["0.123", "12.50", "3.00", "-0.500"]);
  });

  test("shows a dash for missing values and keeps text", async ({ page }) => {
    expect(await page.evaluate(() => [fmt(null), fmt(undefined), fmt("abc")])).toEqual(["–", "–", "abc"]);
  });
});

test.describe("bestExperiment (which candidate to approve)", () => {
  test("picks the candidate with the lowest MAE", async ({ page }) => {
    const id = await page.evaluate(() => bestExperiment({ experiments: [
      { experiment_id: "a", status: "completed", baseline_metrics: { mae: 10 }, candidate_metrics: { mae: 9.5 } },
      { experiment_id: "b", status: "completed", baseline_metrics: { mae: 10 }, candidate_metrics: { mae: 8.2 } },
    ] }).experiment_id);
    expect(id).toBe("b");
  });

  test("ignores failed experiments", async ({ page }) => {
    const id = await page.evaluate(() => bestExperiment({ experiments: [
      { experiment_id: "bad", status: "failed", baseline_metrics: { mae: 10 }, candidate_metrics: { mae: 1 } },
      { experiment_id: "ok", status: "completed", baseline_metrics: { mae: 10 }, candidate_metrics: { mae: 9 } },
    ] }).experiment_id);
    expect(id).toBe("ok");
  });

  test("returns nothing when no experiment produced a candidate", async ({ page }) => {
    const foundNothing = await page.evaluate(() => [
      bestExperiment({ experiments: [{ experiment_id: "x", status: "failed", error: "boom" }] }),
      bestExperiment({ experiments: [] }),
      bestExperiment(null),
    ].map((result) => result === undefined));
    expect(foundNothing).toEqual([true, true, true]);
  });
});


test("real experiment with unchanged or worse RMSE cannot be approved", async ({ page }) => {
  const result = await page.evaluate(() => [4.38, 5.1, 4.0].map((candidate) => {
    const e = {experiment_id: "replay", artifact_ref: "gs://bucket/model.joblib",
      metric_comparison: [{metric: "rmse", baseline: 4.38, candidate}]};
    return Boolean(bestExperiment({experiments: [e]}));
  }));
  expect(result).toEqual([false, false, true]);
});
