import { test, expect } from "@playwright/test";
test.beforeEach(async ({ request, context }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: {} });
  const response = await context.request.post("http://127.0.0.1:3100/api/auth/login", { headers: { "X-SmartOffice-Client": "web" }, data: { username: "admin", password: "test-admin-password-2026" } });
  expect(response.ok()).toBe(true);
});
test("monitoring labels demo and hides unavailable camera counts", async ({ page }) => {
  await page.goto("/monitoring");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Monitoring ruang kerja");
  await expect(page.getByText("DEMO", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Simulasi · bukan data alat")).toHaveCount(3);
  await page.getByRole("button", { name: "Jeda pembaruan" }).click();
  await expect(page.getByText("DIJEDA", { exact: true }).first()).toBeVisible();
});
test("empty sensor dataset blocks real export and does not fabricate predictions", async ({ page }) => {
  await page.goto("/datasets/sensors");
  await expect(page.getByRole("heading", { name: "Belum ada pembacaan sensor" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Unduh CSV asli", exact: true })).toBeDisabled();
  await expect(page.getByText("MODEL BELUM DIHUBUNGKAN", { exact: true })).toBeVisible();
});
test("populated sensor table has 12 real rows and export works through proxy", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true } });
  await page.goto("/datasets/sensors");
  await expect(page.locator("tbody tr")).toHaveCount(12);
  await page.screenshot({ path: test.info().outputPath("sensor-dataset-populated.png"), fullPage: true });
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Unduh CSV asli", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("test.csv");
});
test("offline is explicit and retry recovers without inventing data", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { offline: true } });
  await page.goto("/datasets/sensors");
  await expect(page.getByText("Koneksi server terputus")).toBeVisible();
  await expect(page.getByRole("button", { name: "Unduh CSV asli", exact: true })).toBeDisabled();
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true } });
  await page.getByRole("button", { name: "Coba lagi", exact: true }).click();
  await expect(page.locator("tbody tr")).toHaveCount(12);
  await expect(page.getByText("Koneksi server terputus")).toHaveCount(0);
});
test("stale sensor readings never receive a live badge", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { live: true, stale: true } });
  await page.goto("/monitoring");
  await expect(page.getByText("KEDALUWARSA", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Pembacaan SCD40 terbaru", { exact: true })).toHaveCount(0);
});
test("camera controls use existing Flask endpoints", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { live: true } });
  await page.goto("/monitoring");
  await expect(page.getByRole("button", { name: "Ambil snapshot", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: "Ambil snapshot", exact: true }).click();
  await expect(page.getByText("Snapshot berhasil disimpan.")).toBeVisible();
  await page.getByRole("button", { name: "Jeda pratinjau kamera" }).click();
  await expect(page.locator('img[src^="/video_feed"]')).toHaveCount(0);
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.some((call: { path: string }) => call.path === "/api/snapshot")).toBe(true);
  await page.getByRole("button", { name: "Cari kamera" }).click();
  await expect(page.getByRole("combobox", { name: "Sumber kamera" }).getByRole("option", { name: "Kamera 2" })).toHaveCount(1);
  await page.getByRole("combobox", { name: "Sumber kamera" }).selectOption("1");
  await page.getByRole("button", { name: "Gunakan kamera" }).click();
  await expect(page.getByText("Pilihan kamera disimpan.")).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Sumber kamera" })).toHaveValue("1");
  await page.getByRole("button", { name: "Matikan Kamera" }).click();
  await expect(page.getByRole("button", { name: "Nyalakan Kamera" })).toBeVisible();
  await expect(page.locator('img[src^="/video_feed"]')).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Cari kamera" })).toBeDisabled();
});

test("dashboard separates measured warning from the forecast and shows occupancy context", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { forecast: true } });
  await page.goto("/monitoring");
  await expect(page.getByText("Sedang", { exact: true })).toBeVisible();
  await expect(page.getByText("Perkiraan Bahaya", { exact: true })).toBeVisible();
  await expect(page.getByText(/Kamera mendeteksi 4 orang/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ringkasan 24 jam" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Prediction Ruang" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Riwayat kondisi ruang" })).toBeVisible();
  await expect(page.getByText("Jalur terakhir")).toBeVisible();
  await expect(page.getByText(/Kembali normal/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Prediksi vs aktual" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /Masuk zona, kejadian/ })).toBeVisible();
});
test("settings preserve edits during polling and submit normalized zone", async ({ page, request }) => {
  await page.goto("/settings");
  const save = page.getByRole("button", { name: "Terapkan pengaturan" });
  await expect(save).toBeEnabled();
  await page.getByLabel("Ambang confidence").fill("50");
  await expect(page.getByText("Perubahan deteksi belum disimpan", { exact: true })).toBeVisible();
  await page.waitForTimeout(4300);
  await expect(page.getByLabel("Ambang confidence")).toHaveValue("50");
  await save.click();
  await expect(page.getByText("Perubahan berhasil disimpan.")).toBeVisible();
  await expect(page.getByText("Pengaturan deteksi tersimpan", { exact: true })).toBeVisible();
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.find((call: { path: string }) => call.path === "/api/detection/settings").body).toEqual({ confidence: .5, zone: { x1: .12, y1: .15, x2: .88, y2: .92 } });
});
test("invalid zone is blocked before mutation", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByRole("button", { name: "Terapkan pengaturan" })).toBeEnabled();
  await page.getByLabel("Batas kiri").fill("90");
  await page.getByRole("button", { name: "Terapkan pengaturan" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Lebar dan tinggi zona" })).toContainText("Lebar dan tinggi zona harus minimal 10%");
});
test("deletion requires explicit typed confirmation and supports keyboard cancel", async ({ page, request }) => {
  await page.goto("/settings");
  const trigger = page.getByRole("button", { name: "Hapus data kamera & audio", exact: true });
  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Hapus permanen" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(trigger).toBeFocused();
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.some((call: { path: string }) => call.path === "/api/data/clear")).toBe(false);
});
test("vision review and audio labels post to the correct sample", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { populated: true } });
  await page.goto("/datasets/vision");
  await page.getByLabel("Jumlah aktual").fill("3");
  await page.getByRole("button", { name: "Konfirmasi", exact: true }).click();
  await expect(page.getByText("Ulasan tersimpan.")).toBeVisible();
  await page.goto("/settings");
  await page.getByRole("button", { name: "Tandai sampel audio 1 sebagai Hening" }).click();
  await expect(page.getByText("Label audio tersimpan.")).toBeVisible();
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.find((call: { path: string }) => call.path === "/api/evaluation/1/review").body).toEqual({ actual_count: 3 });
  expect(calls.find((call: { path: string }) => call.path === "/api/audio/review/1").body).toEqual({ actual_label: "quiet" });
});
test("vision review splits samples into pages of ten", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { many_samples: true } });
  await page.goto("/datasets/vision");
  const pager = page.getByRole("navigation", { name: "Halaman sampel" });
  await expect(pager.getByText("Halaman 1 dari 3")).toBeVisible();
  await expect(page.locator(".review-sample")).toHaveCount(10);
  await expect(page.getByText(/confidence 86%/).first()).toBeVisible();
  await expect(pager.getByRole("button", { name: "Sebelumnya" })).toBeDisabled();
  await pager.getByRole("button", { name: "Berikutnya" }).click();
  await expect(pager.getByText("Halaman 2 dari 3")).toBeVisible();
  await expect(page).toHaveURL(/page=2/);
  await expect(page.getByRole("heading", { name: /Sampel #13/ })).toBeVisible();
  await page.reload();
  await expect(pager.getByText("Halaman 2 dari 3")).toBeVisible();
  await pager.getByLabel("Ke halaman").fill("3");
  await pager.getByRole("button", { name: "Buka" }).click();
  await expect(pager.getByText("Sampel 21–23 dari 23")).toBeVisible();
  await expect(page.locator(".review-sample")).toHaveCount(3);
  await expect(pager.getByRole("button", { name: "Berikutnya" })).toBeDisabled();
  await pager.getByRole("button", { name: "Sebelumnya" }).click();
  await expect(pager.getByText("Halaman 2 dari 3")).toBeVisible();
  await page.getByRole("button", { name: "Semua", exact: true }).click();
  await expect(pager.getByText("Halaman 1 dari 3")).toBeVisible();
  await expect(page).toHaveURL(/status=all/);
  await expect(page).not.toHaveURL(/page=/);
  await page.setViewportSize({ width: 360, height: 760 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const box = await pager.getByRole("button", { name: "Berikutnya" }).boundingBox();
  expect(box!.height).toBeGreaterThanOrEqual(44);
});
test("a sample whose photo file is gone shows a placeholder instead of a broken image", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { many_samples: true } });
  await page.goto("/datasets/vision");
  await expect(page.getByRole("img", { name: "Sampel deteksi nomor 21: foto tidak tersedia" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pratinjau Sampel deteksi nomor 21" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Pratinjau Sampel deteksi nomor 22" })).toBeVisible();
  await expect(page.getByText("Belum ditinjau", { exact: true }).locator("xpath=ancestor::h3")).toHaveCount(0);
});
test("pressing Enter saves a sample and moves focus to the next one", async ({ page, request }) => {
  await request.post("http://127.0.0.1:5051/test/control", { data: { many_samples: true } });
  await page.goto("/datasets/vision");
  const first = page.locator("#count-23");
  await first.fill("4");
  await first.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Sampel #23 tersimpan: 4 orang." })).toBeVisible();
  await expect(page.locator("#count-22")).toBeFocused();
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.find((call: { path: string }) => call.path === "/api/evaluation/23/review").body).toEqual({ actual_count: 4 });
});
test("all routes fit narrow screens and navigation works with keyboard", async ({ page }) => {
  test.setTimeout(90000);
  const runtimeErrors: string[] = [];
  page.on("pageerror", error => runtimeErrors.push(error.message));
  const titles: Record<string, string> = {
    "/monitoring": "Monitoring ruang kerja", "/datasets/sensors": "Dataset sensor",
    "/datasets/vision": "Dataset kamera", "/models": "Model & validasi", "/settings": "Pengaturan ruang kerja",
  };
  for (const width of [320, 375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of ["/monitoring", "/datasets/sensors", "/datasets/vision", "/models", "/settings"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(titles[path]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      if ((width === 375 || width === 1440) && (path === "/monitoring" || path === "/datasets/sensors")) {
        if (width > 760) {
          await page.mouse.move(700, 350);
          await expect(page.getByRole("complementary", { name: "Navigasi utama" })).toHaveCSS("width", "84px");
        }
        await page.screenshot({ path: test.info().outputPath(`${path === "/monitoring" ? "monitoring" : "sensor-dataset"}-${width}.png`), fullPage: true, animations: "disabled" });
      }
    }
  }
  await page.setViewportSize({ width: 375, height: 900 });
  await page.getByRole("button", { name: "Buka menu" }).click();
  await page.getByRole("link", { name: "Dataset sensor", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/datasets\/sensors/);
  expect(runtimeErrors).toEqual([]);
});
