# PaketAsrama - Sistem Notifikasi Paket

Aplikasi web Flask untuk pencatatan paket asrama, notifikasi warga, rekap shift petugas, dan integrasi Telegram/WhatsApp.

## Cara Menjalankan

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Jalankan aplikasi:

```bash
python app.py
```

3. Buka:

```text
http://localhost:5000
```

## Akun Default Petugas

- No HP: `08000000000`
- Password: `admin123`

Password bisa diganti langsung dari dashboard petugas.

## Konfigurasi Integrasi

Semua token sebaiknya disimpan lewat environment variable:

```bash
set TELEGRAM_TOKEN=token_bot_telegram
set WHATSAPP_API_URL=https://provider-whatsapp.example/send
set WHATSAPP_API_TOKEN=token_provider_whatsapp
set TRACKING_API_URL=https://provider-resi.example/track
set TRACKING_API_TOKEN=token_provider_resi
set AI_AUTO_REPLY_LIMIT=5
```

Jika WhatsApp atau tracking resi belum dikonfigurasi, aplikasi memakai mode demo agar fitur tetap bisa diuji.

## Telegram

- Warga kirim `/start` ke bot Telegram.
- Bot membalas Chat ID.
- Warga menyimpan Chat ID dari dashboard warga.
- Petugas bisa broadcast pengumuman ke semua warga yang sudah menyimpan Chat ID.
- Webhook bot tersedia di `/telegram/webhook`.

## Fitur Utama

- OTP WhatsApp untuk login warga, dengan fallback mode demo.
- Input paket dengan foto, nomor resi, kurir, dan status tracking.
- Notifikasi paket masuk via Telegram.
- Pengingat otomatis jika paket belum diambil lebih dari 24 jam.
- Auto hapus data paket yang sudah diambil setelah 30 hari.
- Rekap harian paket masuk/keluar untuk petugas berikutnya.
- Catatan warga untuk petugas.
- Rating pelayanan petugas setelah paket diambil.
- Tambah/hapus akun warga dari dashboard petugas.
- Ganti password petugas dari web.
- Filter riwayat paket berdasarkan tanggal.
- Export data paket dalam format CSV yang bisa dibuka di Excel.
- Broadcast pengumuman Telegram.
- Jam operasional pos 06.00-17.00 WIB.
- Chatbot Telegram tanya jawab dengan limit harian.
- Helper scan label untuk mencari kandidat warga berdasarkan teks label/nama/kamar.
- Mode gelap dan pilihan bahasa Indonesia/Inggris.

## Catatan OCR/AI Label

Saat ini helper scan label memakai teks label atau nama file foto sebagai dasar pencarian kandidat warga mirip. Untuk OCR foto label otomatis penuh, sambungkan provider OCR/AI pilihan lalu isi hasil bacanya ke endpoint `/petugas/scan-label`.
