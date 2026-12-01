// Review queue stepper and KPI threshold tones (dashboard polish, December 2026).
import { test, expect } from "@playwright/test";


test.beforeEach(async ({ context }) => {
  await context.request.post("/api/auth/login", { headers: { "X-SmartOffice-Client": "web" }, data: { username: "admin", password: "test-admin-password-2026" } });
});

test("stepper posts the stepped count", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true } });
  await page.goto("/datasets/vision");
  await expect(page.getByRole("progressbar", { name: "Progres ulasan sampel" })).toBeVisible();
  const input = page.getByLabel("Jumlah aktual");
  await expect(input).toHaveValue("2");
  await page.getByRole("button", { name: "Tambah satu orang" }).click();
  await page.getByRole("button", { name: "Tambah satu orang" }).click();
  await page.getByRole("button", { name: "Kurangi satu orang" }).click();
  await expect(input).toHaveValue("3");
  await expect(page.getByText("Koreksi +1 dari prediksi")).toBeVisible();
  await input.press("Enter");
  await expect(page.getByText("Ulasan tersimpan.")).toBeVisible();
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.find((call: { path: string }) => call.path === "/api/evaluation/1/review").body).toEqual({ actual_count: 3 });
});

test("threshold tones follow live readings only", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true, live: true } });
  // Lower thresholds so the mock's 720 ppm / 25,4 °C cross them: CO2 Bahaya, suhu Sedang.
  await page.route("**/api/sensors/insights", async route => {
    const response = await route.fetch();
    const body = await response.json();
    body.thresholds = { co2_moderate: 600, co2_high: 700, temp_moderate: 25, temp_high: 30 };
    await route.fulfill({ response, json: body });
  });
  await page.goto("/monitoring");
  await expect(page.locator(".metric-card.is-high")).toHaveCount(1);
  await expect(page.locator(".metric-card.is-moderate")).toHaveCount(1);
  await expect(page.locator(".metric-card.is-high")).toContainText("Bahaya");
  await expect(page.locator(".metric-spark").first()).toBeVisible();
  await page.getByRole("button", { name: "Jeda pembaruan" }).click();
  await expect(page.locator(".metric-card.is-high, .metric-card.is-moderate")).toHaveCount(0);
});

test("sensor dataset presets reuse the date filter for chart, table and export", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true } });
  const loaded = page.waitForRequest(r => r.url().includes("/api/sensors/dataset?") && r.url().includes("limit=200"));
  await page.goto("/datasets/sensors");
  await loaded;
  await expect(page.locator("tbody tr")).toHaveCount(12);
  await expect(page.getByRole("region", { name: "Ringkasan dataset sensor" })).toContainText("100");
  await expect(page.getByRole("img", { name: /Tren karbon dioksida dataset/ })).toBeVisible();
  const filtered = page.waitForRequest(r => r.url().includes("/api/sensors/dataset?") && r.url().includes("from="));
  await page.getByRole("button", { name: "7 hari", exact: true }).click();
  await filtered;
  await expect(page.getByRole("button", { name: "7 hari", exact: true })).toHaveAttribute("aria-pressed", "true");
  const download = page.getByRole("link", { name: "Unduh CSV asli", exact: true });
  await expect(download).toHaveAttribute("href", /from=.*to=/);
  const params = new URL((await download.getAttribute("href"))!, "http://localhost").searchParams;
  expect(Date.parse(params.get("to")!) - Date.parse(params.get("from")!)).toBe(7 * 24 * 3600000);
  await page.getByRole("button", { name: "Reset tanggal" }).click();
  await expect(download).toHaveAttribute("href", "/api/sensors/export");
  await expect(page.getByLabel("Dari tanggal")).toHaveValue("");
});
