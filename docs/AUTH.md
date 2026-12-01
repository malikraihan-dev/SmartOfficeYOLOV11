# Akun dan akses VisiAir

Pengguna mendaftar di `/register` dan masuk dengan email serta kata sandi. Admin tetap masuk dengan nama pengguna. Di **User Management** (`/users`), admin dapat meninjau pendaftaran, menambah akun pengguna aktif, menyimpan perubahan profil, memblokir, membuka blokir, dan menghapus akun. Pemblokiran mencabut seluruh sesi pengguna. Pembukaan blokir mengembalikan status persetujuan sebelumnya.

## Siapkan akun sekali

Dengan Docker, jalankan `docker compose exec backend python manage_admin.py`. Tanpa Docker, jalankan `python backend/manage_admin.py` dari root proyek. Isi nama pengguna dan kata sandi 12–128 karakter. Menjalankan skrip dengan nama yang sama mereset kata sandi dan mencabut sesi akun tersebut.

## Persetujuan pengguna

- Pendaftaran mandiri selalu menunggu keputusan admin. Pengguna memeriksa status di `/account` setelah masuk.
- Untuk pendaftaran email dan kata sandi, admin memeriksa kepemilikan email melalui saluran organisasi sebelum memberi akses. Halaman pendaftaran admin menandai email yang perlu diperiksa.
- Pengguna yang disetujui dapat membaca ringkasan dan riwayat sensor di `/monitoring`. Kamera, snapshot, ekspor dataset, pengaturan, dan keputusan pendaftaran hanya tersedia untuk admin.
- Identitas Google memakai `sub`. Email yang sudah terdaftar tetap memakai metode awal. Akses yang ditolak tetap dibatasi.

## Google OpenID Connect

1. Buat OAuth client bertipe **Web application** di Google Cloud dan tambahkan redirect URI sesuai origin. Untuk pengembangan dengan `http://localhost:3000`, gunakan `http://localhost:3000/api/auth/google/callback`.
2. Isi `SMARTOFFICE_PUBLIC_URL`, `SMARTOFFICE_GOOGLE_CLIENT_ID`, dan `SMARTOFFICE_GOOGLE_CLIENT_SECRET` dalam `.env` di root proyek. Gunakan HTTPS untuk origin di luar localhost.
3. Mulai ulang backend. Untuk Compose, jalankan `docker compose up -d backend frontend`. Buka aplikasi dari origin yang sama dengan redirect URI.

Jika kredensial sudah dikonfigurasi, tombol Google tampil di `/login` dan `/register`. Gunakan daftar pengguna uji Google Cloud jika layar persetujuannya masih dalam mode pengujian. Lihat [panduan Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).

## Penyimpanan dan sesi

- Akun dan sesi menggunakan PostgreSQL jika `DATABASE_URL` disetel. Lokal dengan SQLite memakai `backend/instance/admin_auth.db`. `SMARTOFFICE_AUTH_DB` dapat menentukan target autentikasi secara eksplisit.
- Kata sandi di-hash dengan Werkzeug scrypt. Token sesi acak hanya dikirim lewat cookie `smartoffice_admin` (HttpOnly, SameSite=Lax, Path=/); database menyimpan hash SHA-256 token.
- Sesi kedaluwarsa setelah 8 jam. Logout menghapus cookie dan mencabut sesi di database, sehingga cookie lama tidak dapat dipakai ulang.
- Sebelum halaman admin dirender, Next.js memverifikasi cookie ke backend dengan `no-store`. Backend memeriksa sesi kembali pada setiap akses API, gambar, unduhan, dan video. Mutasi memerlukan `X-CSRF-Token` sesuai sesi.
- Login dibatasi 10 percobaan gagal per alamat selama 15 menit. Di balik proxy lokal, klien dapat berbagi alamat; gunakan pengaturan proxy/rate limiter yang sesuai sebelum deployment lebih luas.

## Kontrak API

| Endpoint | Permintaan / respons |
| --- | --- |
| `GET /api/auth/session` | Status sesi, peran akun, dan token CSRF untuk sesi aktif. Pengguna biasa juga menerima email dan status pendaftaran. |
| `GET /api/auth/providers` | Status ketersediaan tombol Google. |
| `POST /api/auth/register` | JSON `{name,email,password}`, header `X-SmartOffice-Client: web`. Merespons 202 untuk data yang valid. |
| `POST /api/auth/login` | JSON `{username,password}`, header `X-SmartOffice-Client: web`. Origin browser harus sesuai daftar yang diizinkan. Berhasil: HTTP 200 + Set-Cookie; salah: 401; belum setup: 503; terlalu banyak: 429 + Retry-After. |
| `POST /api/auth/logout` | Cookie sesi + `X-CSRF-Token`; mencabut sesi. |
| `GET /api/auth/users` | Daftar akun pengguna untuk admin. |
| `POST /api/auth/users` | Admin membuat akun pengguna aktif dengan nama, email, dan kata sandi. |
| `PATCH /api/auth/users/<id>` | Admin menyimpan profil dan kata sandi opsional. Akun Google hanya menerima perubahan nama. |
| `POST /api/auth/users/<id>/block` | Admin mengirim `{blocked:true}` atau `{blocked:false}`. |
| `DELETE /api/auth/users/<id>` | Admin menghapus akun pengguna dan sesi terkait. |
| `POST /api/auth/registrations/<id>/decision` | Admin mengirim `{status:"active"}` atau `{status:"rejected"}` dengan CSRF. |

API aplikasi, `/video_feed`, `/snapshots/*`, dan `/training_data/*` mengembalikan 401 tanpa sesi. Mutasi tanpa token CSRF valid mengembalikan 403. Respons privat memakai `Cache-Control: no-store`. Frontend mengarahkan sesi tidak valid kembali ke login.

## ESP32 terpisah dari sesi admin

`POST /api/scd40` tetap dapat digunakan firmware yang ada tanpa cookie admin. Secara default autentikasi perangkat belum diaktifkan. Jika variabel `SMARTOFFICE_DEVICE_TOKEN` diatur pada server, firmware harus mengirim header `X-Device-Token` yang cocok. Jangan menyimpan token tersebut dalam source publik. Token ini tidak memberi akses ke dashboard atau endpoint admin.

## Konfigurasi server

Variabel berikut dibaca dari environment proses Python, bukan otomatis dari `.env.local` milik Next.js:

| Variabel | Default / penggunaan |
| --- | --- |
| `SMARTOFFICE_AUTH_DB` | `instance/admin_auth.db` |
| `SMARTOFFICE_WEB_ORIGIN` | Origin login yang diizinkan, pisahkan koma. Default `http://127.0.0.1:3000,http://localhost:3000`. Untuk deployment atur origin publik HTTPS yang tepat. |
| `SMARTOFFICE_COOKIE_SECURE` | Set `1` pada deployment HTTPS. HTTP lokal memakai cookie non-Secure agar pengembangan lokal dapat berjalan. |
| `SMARTOFFICE_DEVICE_TOKEN` | Opsional untuk ingest ESP32. |

SQLite akun perlu backup tersendiri dengan izin file terbatas. Jangan membuka server pengembangan Flask ke internet. Deployment banyak pengguna masih memerlukan HTTPS, proxy tepercaya, retensi/backup, dan pengelolaan peran/perangkat yang lebih lengkap.
