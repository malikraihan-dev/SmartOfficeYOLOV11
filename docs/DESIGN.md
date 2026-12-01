# Desain halaman dan struktur informasi

## Navigasi Next.js yang diimplementasikan

| Halaman | Isi utama |
| --- | --- |
| Beranda publik | Pratinjau interaktif berlabel ilustrasi, fitur, alur perangkat, serta tautan masuk dan daftar |
| Masuk dan daftar | Email dan kata sandi, nama pengguna admin, serta Google jika dikonfigurasi. Halaman masuk menampilkan pratinjau dasbor |
| Status akun | Status persetujuan dan tombol periksa ulang |
| User Management | Pencarian dan filter akun, persetujuan, edit, tambah, blokir, buka blokir, dan hapus |
| Monitoring | Kamera, okupansi, suhu/CO₂/kelembapan, status sumber, waktu pembaruan |
| Dataset sensor | Jumlah baris, periode data, tabel, unduhan asli/dummy, panduan Colab |
| Dataset kamera | Foto, anotasi, evaluasi deteksi dan ekspor |
| Model | Jenis model, versi, sumber training, horizon dan metrik; aktivasi setelah validasi |
| Pengaturan | Koneksi perangkat, zona kerja, ambang dan konfigurasi |

Frontend berjalan pada port 3000. Backend Flask menyediakan status layanan di `/api/health` pada port 5000.

VisiAir memakai logo gelombang nadi, ikon garis Lucide, permukaan solid, dan angka tabular. `frontend/src/styles/visiair.css` mengatur identitas visual, halaman publik, dan halaman akun. Layout dan komponen bersama mengatur kartu, tabel, dan navigasi dasbor. Menu ponsel mendukung Escape, focus trap, dan pengembalian fokus. Tombol hapus memakai konfirmasi ketik HAPUS.

Sidebar desktop tetap ringkas 84 px dan terbuka 268 px saat kursor mendekati tepi. Login memakai dua panel pada desktop dan satu kolom pada ponsel. Topbar menampilkan nama akun, peran, dan tombol keluar.

## Gaya visual

- Warna dasar `#102d32`, mint `#91f0cc`, dan latar halaman `#f1f5f3`. Status memakai label teks, ikon, dan warna.
- Gunakan ikon garis seragam, radius kartu 14 px, dan jarak antarkartu 16–24 px.
- Teks angka menggunakan tabular numerals. Tampilkan satuan dekat angka.

## Komponen yang dapat dipakai ulang

### Penyesuaian monitoring, 10 November 2026

Monitoring menampilkan ringkasan metrik dan kamera sebelum panel riwayat sensor agar kondisi ruang lebih cepat ditemukan. Panel dan kartu metrik di halaman ini memakai latar putih solid; kartu grafik sensor memakai teal solid. Blur tetap terbatas pada shell navigasi, sementara halaman lain mengikuti tema sebelumnya. Metadata waktu dan status memakai 12–13 px, deskripsi panel 14 px, serta judul grafik 16 px agar lebih mudah dibaca. Aturan dibatasi oleh `.monitoring-page`.

OfficeShell, PageHeader, MetricCard, SourceBadge, TimestampLabel, SensorTable,
DatasetDownloadActions, EmptyState, ConnectionNotice, TrainingSteps, ModelStatusCard.

ProductPreview pada beranda dan login berlabel DEMO · ILUSTRASI. LiveTelemetry mengambil pembacaan SCD40 dari API terautentikasi, menampilkan urutan waktu, memilih CO₂ atau suhu, dan mengikuti jeda pembaruan. Grafik menunjukkan status kosong ketika riwayat belum tersedia.

## Perilaku dataset

Monitoring memiliki strip status kamera, SCD40 dan audio. Umur frame/pembacaan dihitung dari timestamp sumber, terpisah dari waktu pemeriksaan server; audio hanya menyatakan ketersediaan karena API belum memberi timestamp segmen. Penghitung umur bukan live-region agar tidak mengganggu pembaca layar setiap detik.

Grafik sensor menyediakan 12 terbaru, 1 jam, 24 jam dan 7 hari; rentang berbatas maksimum 200 pembacaan terbaru, bukan agregasi seluruh periode. Backend menerapkan parameter `period`, `from` dan `to` dengan query terparameterisasi. Filter tanggal dataset memakai tengah malam zona browser, mengubahnya ke ISO UTC, dan menerapkan akhir rentang eksklusif pada hari berikutnya. Ringkasan, tabel dan ekspor CSV memakai rentang identik. Data filter sebelumnya dikosongkan ketika URL polling berubah.

Gambar evaluasi kamera dibuka dalam dialog native dengan tombol tutup, Escape dan pengembalian fokus. Pengaturan deteksi dan audio menunjukkan perubahan belum disimpan berdasarkan nilai terakhir yang berhasil dikirim; kegagalan menyimpan tidak menghapus penanda. Polling tidak menimpa edit pengguna.

Ringkasan mengambil data asli yang tersimpan, bukan angka buatan. Empty state menjelaskan bahwa
ESP32 harus mengirim data. Unduh CSV asli nonaktif bila belum ada baris atau API gagal.
Dummy diberi nama yang eksplisit. Tabel menampilkan 12 data terbaru, sementara ekspor mencakup
seluruh riwayat. Menambah pagination/filter tanggal merupakan tahap berikutnya bila diperlukan.

## Aksesibilitas dan responsivitas

Desktop: tabel dan langkah training dua kolom. Ponsel: satu kolom; tabel dapat digeser tanpa
menggeser seluruh halaman. Gunakan judul, label kolom, focus ring, tombol native, dan pesan error
yang bisa dibaca pembaca layar. Jangan mengumumkan setiap polling sebagai live-region agar
pembaca layar tidak terus terganggu.

## Status yang wajib berbeda

- LIVE: pembacaan sensor baru tersedia.
- DEMO: simulasi, bukan pembacaan alat.
- TERPUTUS/kedaluwarsa: status saat ini tidak dapat dipercaya.
- Riwayat tersimpan: data historis ada, tidak menyatakan perangkat sedang online.
- Model belum dihubungkan: tidak menampilkan prediksi atau skor palsu.

Pada tahap integrasi model, tampilkan waktu pengamatan, waktu target prediksi, versi model dan
satuan. Jangan mengubah batas CO₂/suhu menjadi klaim nyaman/aman tanpa kriteria yang disepakati.
