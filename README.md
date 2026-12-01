# VisiAir

Dashboard web untuk pemantauan ruang kerja menggunakan Python, Flask, OpenCV, dan YOLOv11. Aplikasi menampilkan video kamera langsung, deteksi penghuni dan objek meja, status aktivitas, serta pencatatan data untuk evaluasi. Sensor SCD40 melalui ESP32 dapat mengirim data kualitas udara ke server.

Frontend Next.js tersedia di `frontend/`, dengan monitoring, dataset sensor dan kamera, model, pendaftaran pengguna, serta pengaturan. Backend Flask di `backend/` mengelola perangkat, model YOLOv11, autentikasi, dan data di PostgreSQL atau SQLite. Status layanan tersedia di `http://127.0.0.1:5000/api/health`.

Beranda dan halaman login memuat grafik interaktif berlabel ilustrasi. Pengguna dapat mendaftar di `/register` dan memeriksa persetujuan di `/account`. Admin membuka **User Management** di `/users`.

## Kontrol dan ringkasan ruang

- Kamera mulai dalam keadaan mati. Admin menyalakan atau melepas webcam dari panel kamera. Menjeda pratinjau hanya menjeda video di browser. Untuk instalasi yang membutuhkan kamera aktif saat startup, atur `SMARTOFFICE_CAMERA_AUTOSTART=1`.
- Monitoring menampilkan pembacaan terakhir, puncak dan waktu puncak 24 jam, serta perkiraan 15 menit dari tren pembacaan per menit dalam 30 menit terakhir. Perkiraan perlu sedikitnya enam kelompok bacaan per menit, tanpa jeda melebihi lima menit. Data kedaluwarsa menunda perkiraan.
- Admin dapat mengubah ambang CO₂ dan suhu pada panel peringatan. Level terukur Bahaya perlu tiga kelompok pembacaan per menit berturut-turut di atas ambang untuk metrik yang sama. Level perkiraan ditampilkan terpisah. Okupansi dan kejadian masuk zona adalah konteks dari kamera. Aliran udara perlu pengukuran tersendiri.
- **User Management** menampilkan 100 tindakan administrator terbaru pada akun pengguna. Pencatatan dimulai saat versi ini dijalankan.

## Menjalankan frontend baru

Peta struktur kode tersedia melalui [Graphify khusus proyek](docs/GRAPHIFY.md), termasuk cara query dan memperbarui grafik selama pengembangan.

Lihat [panduan autentikasi](docs/AUTH.md) untuk peran pengguna, persetujuan pendaftaran, dan konfigurasi Google.

Kebutuhan tambahan: Node.js 22.20+ dengan npm. Python memakai dependensi di `backend/requirements.txt`.

Dari folder `SmartOfficeYOLOV11`, siapkan dependensi backend (`backend/`) dan frontend (`frontend/`) serta akun admin sekali:

```powershell
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
python backend/manage_admin.py
```

### Koneksi Database PostgreSQL (Opsional, Fallback ke SQLite)

Salin `backend/.env.example` menjadi `backend/.env` dan atur `DATABASE_URL`:

```dotenv
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/smartoffice
```

Gunakan script `backend/scripts/connect_postgres.py` untuk menguji koneksi, membuat database PostgreSQL secara otomatis, dan menginisialisasi seluruh tabel:

```powershell
python backend/scripts/connect_postgres.py --create-db --init-schema --status
```

Jika `DATABASE_URL` tidak diatur, backend otomatis menggunakan SQLite lokal (`backend/smartoffice.db` dan `backend/instance/admin_auth.db`).

### Menjalankan Seluruh Sistem dengan Docker Compose (Direkomendasikan)

Seluruh 4 layanan (**PostgreSQL**, **Mosquitto MQTT Broker**, **Backend Python/YOLOv11**, dan **Frontend Next.js**) dapat dijalankan sekaligus menggunakan satu perintah dari folder `SmartOfficeYOLOV11`:

Salin `.env.example` di root menjadi `.env` bila ingin mengatur password admin atau variabel Docker Compose:

```powershell
Copy-Item .env.example .env
```

Semua layanan (PostgreSQL, Mosquitto, backend Flask, frontend) berjalan di Docker dengan satu perintah:

```powershell
docker compose up -d --build
```

Hentikan dengan `docker compose stop` (nyalakan lagi dengan `docker compose start`). Log backend: `docker compose logs -f backend`.

Saat container backend menyala pertama kali, `backend/scripts/docker_bootstrap.py` menyiapkan tabel, mengisi data contoh hanya bila `SMARTOFFICE_AUTO_SEED=1`, dan membuat admin awal bila `SMARTOFFICE_ADMIN_PASSWORD` (12–128 karakter) disetel di `.env`. Buat atau reset akun admin dengan `docker compose exec backend python manage_admin.py`.

Akses layanan:
- **Frontend Web & Login**: `http://localhost:3000/login`
- **Backend Health JSON**: `http://localhost:5000/api/health`
- **MQTT Broker (ESP32-S3)**: Port `1883` (topic `smartoffice/scd40/telemetry`)
- **Database PostgreSQL (DBeaver)**: Host `127.0.0.1`, Port `5433`, Database `smartoffice`, User `postgres`, Password `postgres` (atau sesuai `POSTGRES_PASSWORD` di `.env`)

**Kamera dan mikrofon.** Docker Desktop di Windows tidak dapat mengakses webcam dan mikrofon laptop. Untuk memakai webcam laptop dengan backend Docker, jalankan `npm run camera:bridge` di Windows (perlu `pip install opencv-python`), lalu isi `.env` dengan `SMARTOFFICE_CAMERA_SOURCE=http://host.docker.internal:8081/video` dan jalankan `docker compose up -d backend`. Bridge hanya membuka webcam selama backend membaca stream dan hanya mendengarkan di `127.0.0.1`; pilih kamera lain dengan `python scripts/webcam_bridge.py --index 1`. Biarkan terminal bridge terbuka selama memakai kamera. Untuk kamera jaringan, isi `SMARTOFFICE_CAMERA_SOURCE` dengan URL RTSP/HTTP kamera tersebut. Audio tidak tersedia di container. Jika perlu webcam atau mikrofon laptop, hentikan container backend dan frontend (`docker compose stop backend frontend`), lalu jalankan backend langsung di Windows dengan `DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5433/smartoffice` di `backend/.env` agar tetap memakai PostgreSQL Docker (lihat bagian di bawah).

**Memindahkan data SQLite lama ke PostgreSQL.** `python backend/scripts/migrate_sqlite_to_postgres.py` menampilkan rencana salin (dry run). Tambahkan `--apply` untuk menyalin `backend/smartoffice.db` dan `backend/instance/admin_auth.db` (data 30 November 2026 sudah dipindahkan; backup PostgreSQL ada di `backend/instance/`). Penyalinan berjalan dalam satu transaksi dan dibatalkan bila jumlah baris tidak cocok; file SQLite tidak diubah. Sesi login tidak ikut disalin.

### Menjalankan Secara Lokal Tanpa Docker (2 Service Terpisah atau Gabungan)

- **Service Backend mandiri (Port 5000)**:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe app.py
  ```
- **Service Frontend mandiri (Port 3000)**:
  ```powershell
  cd frontend
  npm run dev:web:compat
  ```
- **Gabungan dalam satu terminal (dari root)**:
  ```powershell
  npm run dev
  ```

Buka **http://127.0.0.1:3000/login** dan masuk dengan akun yang dibuat. Flask berjalan di **http://127.0.0.1:5000**. Request `/api/*`, `/video_feed`, `/snapshots/*`, dan `/training_data/*` diteruskan ke Flask oleh Next.js. Sesi memakai cookie HttpOnly, bukan credential di source browser. Salin `frontend/.env.example` menjadi `frontend/.env.local` untuk mengubah `SMARTOFFICE_API_URL`, kemudian mulai ulang Next.js.

`npm run dev` juga dapat dijalankan dari `frontend`. Launcher menjalankan Flask dan Next.js bersama; Ctrl+C menghentikan kedua layanan beserta proses turunannya. Jika satu layanan gagal, layanan lainnya ikut dihentikan. Hentikan server lama di port 3000/5000 sebelum memakai launcher; proses lain tidak dihentikan otomatis. Dependensi tidak diinstal ulang setiap startup.

Python dipilih dari `SMARTOFFICE_PYTHON` bila diatur, virtual environment aktif, `.venv` proyek, lalu perintah `python`. Contoh interpreter khusus: `$env:SMARTOFFICE_PYTHON = 'C:\path\venv\Scripts\python.exe'`. Launcher selalu mengarahkan frontend ke API lokal port 5000; untuk backend eksternal atau yang sudah berjalan, gunakan frontend saja: `cd frontend` lalu `npm run dev:web` (atau `npm run dev:web:compat` di Windows).

Pratinjau UI dari backend fixture pengujian, bukan pengukuran perangkat nyata:

![Landing page SaaS dengan pratinjau ilustratif](docs/screenshots/landing-1440.png)

![Monitoring desktop dengan sensor demo](docs/screenshots/monitoring-1440.png)

Di Windows, launcher memakai compiler WebAssembly untuk kompatibilitas Application Control. `npm run dev:compat` memilih jalur itu secara eksplisit di platform lain. Mode produksi dari `frontend`: `npm run build:compat` lalu `npm start` (atau `npm run build` pada mesin yang mendukung compiler native); backend produksi tetap dikelola terpisah. Override compiler ini memakai API internal Next.js dan perlu diperiksa kembali saat memperbarui Next.js; gunakan `frontend/package-lock.json` yang disediakan.

Ketika Flask mati, halaman login menjelaskan kegagalan koneksi; sesi harus diverifikasi sebelum dashboard dapat dibuka. Pada sesi aktif, polling menampilkan error jika endpoint data gagal. Kamera dan inference dijalankan satu worker bersama per proses backend; beberapa halaman MJPEG membaca frame terbaru yang sama. Jalankan satu proses backend untuk satu kamera fisik. Pengaturan deteksi, zona, dan ambang audio disimpan di tabel `runtime_settings` sehingga tetap bertahan setelah server dimulai ulang. Rincian pengujian dan konfigurasi proxy produksi ada di [frontend/README.md](frontend/README.md).

## Fitur

- Login/logout admin, sesi 8 jam, proteksi API/unduhan/video, dan sidebar otomatis mengikuti kedekatan kursor (menu tombol pada ponsel).
- Deteksi jumlah orang dan objek menggunakan model YOLO.
- Tampilan video kamera langsung, status kamera, FPS, dan waktu inferensi.
- Pelacakan aktivitas/zona dan penyimpanan snapshot.
- Pemeriksaan kualitas frame dan penyamaran wajah jika model YuNet tersedia.
- Pemantauan tingkat audio melalui mikrofon (opsional).
- Data CO₂, suhu, dan kelembapan; mode demo digunakan sebelum data SCD40 diterima.
- Ulasan sampel deteksi/audio dan ekspor data untuk analisis atau pelatihan di Google Colab.
- Penyimpanan riwayat menggunakan PostgreSQL atau fallback SQLite lokal.

## Kebutuhan

- Windows 10/11 (petunjuk di bawah memakai Windows) atau lingkungan Python yang kompatibel.
- Python 3.10 atau versi yang didukung oleh paket Ultralytics yang terpasang.
- Kamera USB/webcam untuk deteksi langsung.
- Mikrofon untuk fitur audio (opsional).
- ESP32 dan sensor SCD40 untuk pembacaan CO₂, suhu, dan kelembapan aktual (opsional).
- Koneksi internet saat instalasi dependensi dan pengunduhan bobot model pertama kali, jika bobot belum tersedia.

## Menjalankan di Windows

1. Pasang Python dan pastikan perintah `python` serta `pip` tersedia di terminal.
2. Buka folder proyek ini.
3. Siapkan dependensi dan akun seperti bagian di atas, lalu jalankan `npm run dev` untuk kedua layanan.
4. Buka [halaman login](http://127.0.0.1:3000/login).

Alternatif melalui PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend/requirements.txt
python backend/app.py
```

Kamera harus dapat diakses oleh proses Flask. Pada panel kamera, **Otomatis** memilih sumber yang bisa membaca frame. Gunakan **Cari kamera**, pilih perangkat, lalu tekan **Gunakan kamera** untuk menyimpan pilihan. Pada Docker Desktop Windows, gunakan backend Windows untuk webcam yang terhubung ke komputer atau konfigurasi kamera jaringan dengan `SMARTOFFICE_CAMERA_SOURCE`. Docker pada Linux dapat memakai perangkat `/dev/video*` yang dipetakan ke container. Model bawaan `yolo11n.pt` dapat diganti melalui `SMARTOFFICE_MODEL`.

## Menghubungkan ESP32 + SCD40 (opsional)

1. Pastikan ESP32, komputer server (Mosquitto MQTT Broker), dan Wi-Fi berada pada jaringan yang sama.
2. Buka `SCD40_ESP32.ino` di Arduino IDE. Pasang library **Sensirion I2C SCD4x**, **U8g2**, dan **PubSubClient** melalui Library Manager.
3. Isi `WIFI_SSID` dan `WIFI_PASSWORD`.
4. Ganti `MQTT_BROKER` dengan IPv4 komputer yang menjalankan Mosquitto (port `1883`, topic `smartoffice/scd40/telemetry`). Jangan gunakan `127.0.0.1` pada ESP32 karena alamat itu menunjuk ke ESP32 sendiri. Endpoint HTTP `POST /api/scd40` juga tetap tersedia bila ingin mengirim via HTTP.
5. Unggah program ke ESP32. Saat data diterima, status sensor di dashboard berubah dari mode demo ke data SCD40.

## Struktur utama

```text
SmartOfficeYOLOV11/
├── docker-compose.yml             # Orkestrasi PostgreSQL, Mosquitto, Backend, Frontend
├── .env.example                   # Template environment untuk Docker Compose
├── backend/                       # Service Backend Python (Flask :5000)
│   ├── app.py                     # Server Flask, deteksi YOLO, API
│   ├── camera_worker.py           # Worker kamera/inference bersama lintas-klien
│   ├── database.py                # Adapter database PostgreSQL & SQLite
│   ├── mqtt_listener.py           # Subscriber MQTT untuk telemetri SCD40
│   ├── settings_store.py          # Penyimpanan persisten pengaturan deteksi & audio
│   ├── admin_auth.py              # Akun, sesi dan perlindungan API
│   ├── manage_admin.py            # Pembuatan/reset akun admin
│   ├── sensor_dataset.py          # Dataset & ekspor sensor SCD40
│   ├── requirements.txt           # Dependensi Python (+ psycopg2-binary, paho-mqtt)
│   ├── .env.example               # Template DATABASE_URL PostgreSQL & MQTT
│   ├── scripts/
│   │   ├── connect_postgres.py    # Script CLI koneksi & init skema PostgreSQL
│   │   ├── docker_bootstrap.py    # Bootstrap DB & admin untuk container backend
│   │   └── publish_mqtt_test.py   # Simulasi publish data SCD40 ke broker MQTT
│   └── tests/                     # Unit test backend, runtime & PostgreSQL adapter
├── frontend/                      # Service Frontend Next.js (:3000)
│   ├── src/                       # Halaman & komponen React/TypeScript
│   ├── scripts/                   # Script launcher & kompatibilitas WASM
│   └── tests/                     # Tes E2E Playwright & mock API
├── docker/mosquitto/              # Konfigurasi Mosquitto MQTT untuk Docker
├── docs/                          # Dokumentasi arsitektur, audit & panduan lokal
├── SCD40_ESP32.ino                # Firmware ESP32-S3 + sensor SCD40 (MQTT)
└── sensor_training/               # Dataset dummy & artefak training SCD40
```

Folder `backend/snapshots/`, `backend/training_data/`, dan `backend/dataset_images/` dibuat otomatis bila belum tersedia. Database `backend/smartoffice.db` juga diinisialisasi saat aplikasi berjalan tanpa `DATABASE_URL`.

## Data dan privasi

Aplikasi menyimpan sampel evaluasi, titik pelacakan, peristiwa kualitas frame, sampel audio, kunjungan zona, dan pembacaan SCD40 ke PostgreSQL/SQLite serta menyimpan gambar pada folder `backend/`. Tombol penghapusan lama mencakup data kamera/audio; riwayat sensor di `sensor_readings` tidak ikut dihapus. Ekspor dan cadangkan data sensor sebelum melakukan pengelolaan database. Pastikan kamera, mikrofon, dan data ruang kerja digunakan sesuai kebijakan privasi organisasi.

## Dataset sensor dan training Colab

1. Jalankan ulang `python backend/app.py` setelah pembaruan ini. Tabel `sensor_readings` dibuat otomatis tanpa menghapus tabel lama.
2. Setelah login, buka [Dataset sensor](http://127.0.0.1:3000/datasets/sensors). Setiap pembacaan valid baru dari `/api/scd40` atau MQTT dicatat otomatis. Riwayat sebelum pembaruan tidak dapat dipulihkan dari nilai terakhir.
3. Pilih **Unduh CSV asli** untuk data yang terkumpul. Data demo dashboard tidak disimpan sebagai data asli. Instalasi saat ini ditujukan untuk satu sensor di satu ruangan.
4. Untuk latihan tanpa alat, gunakan [CSV dummy](sensor_training/scd40_dummy.csv): 30 hari, interval satu menit, 43.200 baris dengan `source=synthetic`.
5. Unggah [notebook SCD40](SmartOffice_Colab_Training_SCD40.ipynb) ke Google Colab. Runtime CPU cukup. Default `DATA_MODE='dummy'` membuat data simulasi sendiri. Pilih `DATA_MODE='upload'` untuk CSV asli atau CSV dummy yang diunduh.
6. Jalankan semua sel. Notebook memprediksi suhu dan CO₂ lima menit ke depan, membandingkan persistence/Ridge/HistGradientBoosting dengan pemisahan waktu, lalu mengunduh ZIP model, metadata, metrik dan grafik.

Hasil dummy hanya latihan alur, bukan akurasi fisik SCD40 atau validasi ruangan nyata. MAE suhu memakai °C dan MAE CO₂ memakai ppm. Model hasil notebook **belum dihubungkan** ke dashboard dan tidak menggantikan bobot YOLO. Contoh hasil simulasi lokal tersedia di `sensor_training/hasil_training_scd40.zip`.

File fitur sensor: `backend/sensor_dataset.py`, `frontend/src/features/sensors/sensor-dataset.tsx`, dan `backend/tests/test_sensor_dataset.py`. Kontrak data dijelaskan di [SENSOR_API.md](docs/SENSOR_API.md).

## Pengujian fitur sensor dan backend

```powershell
cd backend
python -m unittest discover -s tests -v
```

Tes memakai SQLite sementara dan tidak membuka kamera, memuat YOLO, atau mengubah database pengguna. Notebook juga dapat dijalankan di Colab untuk memeriksa training menyeluruh; dependensi training dipasang oleh sel pertama, terpisah dari dependensi web.

## Rancangan migrasi web

Tahap frontend **Next.js (React + TypeScript)** sudah diimplementasikan di `frontend` dengan backend Flask di `backend/`. Backend belum dipindahkan ke FastAPI, database/perangkat tetap pada Python, dan model prediksi sensor belum dihubungkan. Dashboard Flask lama telah dihapus.

- [Arsitektur dan struktur folder](docs/ARCHITECTURE.md): tahapan migrasi dan struktur README yang disarankan.
- [Aturan pengembangan](docs/RULES.md): data, model, kode, dan pengujian.
- [Desain halaman](docs/DESIGN.md): navigasi, komponen, palet, serta status data.

## Catatan

- Jika `sounddevice` atau perangkat input audio tidak tersedia, fitur mikrofon akan nonaktif; fungsi dashboard lainnya tetap dapat digunakan.
- Data lingkungan memakai nilai demo sampai server menerima POST dari ESP32 pada endpoint `/api/scd40`.
- Proyek ini menyediakan notebook `SmartOffice_Colab_Training_YOLOv11.ipynb` dan `SmartOffice_Colab_Analisis.ipynb` untuk alur pelatihan/analisis.
- Informasi lisensi komponen pihak ketiga tersedia di `THIRD_PARTY_NOTICES.txt`.
