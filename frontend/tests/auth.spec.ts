import { test, expect } from "@playwright/test";

test.beforeEach(async ({ request }) => { await request.post("http://127.0.0.1:5051/test/control", { data: {} }); });

test("anonymous requests redirect to login and cannot fetch protected data", async ({ page, request }) => {
  await page.goto("/monitoring");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Masuk ke ruang kendali." })).toBeVisible();
  for (const path of ["/api/status", "/api/sensors/export", "/video_feed", "/training_data/test.svg"]) {
    expect((await request.get(path)).status()).toBe(401);
  }
  await expect(page.getByText("Dashboard Flask", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation")).toHaveCount(0);
});

test("admin can log in, persist session across reload, and log out", async ({ page, context }) => {
  await page.goto("/login");
  await page.getByLabel("Nama pengguna atau email", { exact: true }).fill("admin");
  await page.getByLabel("Kata sandi", { exact: true }).fill("test-admin-password-2026");
  await page.getByRole("button", { name: "Tampilkan kata sandi" }).click();
  await expect(page.getByLabel("Kata sandi", { exact: true })).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Masuk ke dashboard" }).click();
  await expect(page).toHaveURL(/\/monitoring$/);
  const cookie = (await context.cookies()).find(item => item.name === "smartoffice_admin");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Lax");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Monitoring ruang kerja" })).toBeVisible();
  await page.getByRole("button", { name: "Keluar dari akun admin" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await context.request.get("/api/status")).status()).toBe(401);
  await page.goto("/monitoring");
  await expect(page).toHaveURL(/\/login/);
});

test("invalid credentials keep the form with an accessible recovery message", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Nama pengguna atau email", { exact: true }).fill("admin");
  await page.getByLabel("Kata sandi", { exact: true }).fill("wrong-password");
  await page.getByRole("button", { name: "Masuk ke dashboard" }).click();
  const error = page.getByRole("alert").filter({ hasText: "Nama pengguna atau kata sandi" });
  await expect(error).toBeVisible();
  await expect(error).toBeFocused();
  await expect(page.getByLabel("Nama pengguna atau email", { exact: true })).toHaveValue("admin");
  await page.getByLabel("Kata sandi", { exact: true }).fill("test-admin-password-2026");
  await page.getByRole("button", { name: "Masuk ke dashboard" }).click();
  await expect(page).toHaveURL(/\/monitoring$/);
});

test("a member can register, check approval and open read-only monitoring", async ({ page, browser }) => {
  await page.setViewportSize({ width: 320, height: 960 });
  await page.goto("/register");
  await expect(page.getByRole("heading", { name: "Daftar akun" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByLabel("Nama lengkap").fill("Pengguna Uji");
  await page.getByLabel("Alamat email").fill("usertest@example.com");
  await page.getByLabel("Kata sandi", { exact: true }).fill("test-member-password");
  await page.getByLabel("Ulangi kata sandi").fill("test-member-password");
  await page.getByRole("button", { name: "Ajukan pendaftaran" }).click();
  await expect(page.getByRole("heading", { name: "Pendaftaran diterima" })).toBeFocused();
  await page.getByRole("link", { name: "Masuk", exact: true }).click();
  await page.getByLabel("Nama pengguna atau email").fill("usertest@example.com");
  await page.getByLabel("Kata sandi", { exact: true }).fill("test-member-password");
  await page.getByRole("button", { name: "Masuk ke dashboard" }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByRole("heading", { name: "Menunggu persetujuan" })).toBeVisible();
  expect((await page.request.get("/api/member/status")).status()).toBe(403);

  const admin = await browser.newContext();
  try {
    await admin.request.post("/api/auth/login", { headers: { "X-SmartOffice-Client": "web" }, data: { username: "admin", password: "test-admin-password-2026" } });
    const approvals = await admin.newPage();
    await approvals.goto("/users");
    const member = approvals.getByRole("listitem").filter({ hasText: "usertest@example.com" });
    await member.getByRole("button", { name: "Setujui" }).click();
    await approvals.getByRole("dialog", { name: "Setujui pendaftaran" }).getByRole("button", { name: "Konfirmasi" }).click();
    await expect(approvals.getByRole("status").filter({ hasText: "Pengguna Uji · Disetujui" })).toBeVisible();
  } finally { await admin.close(); }

  await page.getByRole("button", { name: "Periksa status" }).click();
  await expect(page).toHaveURL(/\/monitoring$/);
  await expect(page.getByRole("heading", { name: "Kondisi ruang kerja" })).toBeVisible();
  await expect(page.locator(".metric-value").first()).toContainText("720");
  expect((await page.request.get("/video_feed")).status()).toBe(403);
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/monitoring$/);
});

test("expired session redirects on the next protected request", async ({ page, context }) => {
  await context.request.post("/api/auth/login", { headers: { "X-SmartOffice-Client": "web" }, data: { username: "admin", password: "test-admin-password-2026" } });
  await page.goto("/monitoring");
  await expect(page.getByText("Simulasi · bukan data alat")).toHaveCount(3);
  await context.clearCookies();
  await expect(page).toHaveURL(/\/login\?reason=session/, { timeout: 12000 });
});

test("admin can create, edit, block, unblock and delete ordinary accounts", async ({ page, context }) => {
  await context.request.post("/api/auth/login", { headers: { "X-SmartOffice-Client": "web" }, data: { username: "admin", password: "test-admin-password-2026" } });
  await page.setViewportSize({ width: 375, height: 900 });
  await page.goto("/users");
  await expect(page.getByRole("heading", { name: "User Management" })).toBeVisible();
  await page.getByRole("button", { name: "Tambah akun" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Nama lengkap").fill("Akun QA");
  await dialog.getByLabel("Alamat email").fill("qa-management@example.com");
  await dialog.getByLabel("Kata sandi", { exact: true }).fill("test-password-local");
  await dialog.getByRole("button", { name: "Simpan akun" }).click();
  const account = page.getByRole("listitem").filter({ hasText: "qa-management@example.com" });
  await expect(account.getByText("Disetujui")).toBeVisible();
  const filter = page.getByRole("group", { name: "Status", exact: true });
  const blocked = filter.getByRole("button", { name: "Diblokir" });
  await blocked.click();
  await expect(blocked).toHaveAttribute("aria-pressed", "true");
  await expect(account).toHaveCount(0);
  await filter.getByRole("button", { name: "Disetujui" }).click();
  await expect(account).toBeVisible();
  await filter.getByRole("button", { name: "Semua status" }).click();
  await account.getByRole("button", { name: "Edit akun" }).click();
  await dialog.getByLabel("Nama lengkap").fill("Akun QA Diperbarui");
  await dialog.getByRole("button", { name: "Simpan akun" }).click();
  await expect(account.getByText("Akun QA Diperbarui", { exact: true })).toBeVisible();
  await account.getByRole("button", { name: "Blokir", exact: true }).click();
  await dialog.getByRole("button", { name: "Konfirmasi" }).click();
  await expect(account.getByText("Diblokir", { exact: true })).toBeVisible();
  await account.getByRole("button", { name: "Buka blokir" }).click();
  await dialog.getByRole("button", { name: "Konfirmasi" }).click();
  await expect(account.getByText("Disetujui", { exact: true })).toBeVisible();
  await account.getByRole("button", { name: "Hapus", exact: true }).click();
  const deleteButton = dialog.getByRole("button", { name: "Hapus akun" });
  await expect(deleteButton).toBeDisabled();
  await dialog.getByLabel(/Ketik HAPUS/).fill("HAPUS");
  await deleteButton.click();
  await expect(account).toHaveCount(0);
  await expect(page.getByText("Hapus akun · Akun QA Diperbarui")).toBeVisible();
});

test("login fits mobile and desktop without polling camera or status", async ({ page, request }) => {
  for (const width of [320, 375, 768, 1440]) {
    await page.setViewportSize({ width, height: 960 });
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Masuk ke dashboard" })).toBeVisible();
    await expect(page.getByText("DEMO · ILUSTRASI", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (width === 375 || width === 1440) await page.screenshot({ path: test.info().outputPath(`login-${width}.png`), fullPage: true });
  }
  const calls = await (await request.get("http://127.0.0.1:5051/test/calls")).json();
  expect(calls.some((call: { path: string }) => call.path === "/api/status")).toBe(false);
});
