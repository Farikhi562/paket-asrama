import sqlite3
import asyncio
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ===================== KONFIGURASI =====================
TELEGRAM_TOKEN = "8723331108:AAFZKJ-mXJrQyCM545GVV5lj8n--qFJRQtw"  # Sama dengan di app.py
# ======================================================

DB_PATH = 'database.db'

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    nama_telegram = update.effective_user.first_name

    conn = get_db()

    # Cek apakah chat_id sudah terdaftar
    warga = conn.execute('SELECT * FROM warga WHERE telegram_chat_id = ?', (chat_id,)).fetchone()

    if warga:
        await update.message.reply_text(
            f"👋 Halo {warga['nama']}!\n\n"
            f"Telegram kamu sudah terhubung ke sistem paket asrama.\n\n"
            f"Ketik /cek untuk cek status paket kamu."
        )
    else:
        # Simpan chat_id sementara, minta nomor HP
        await update.message.reply_text(
            f"👋 Halo {nama_telegram}!\n\n"
            f"Selamat datang di Bot Notifikasi Paket Asrama Brimob Kwitang.\n\n"
            f"Untuk menghubungkan akun kamu, kirim nomor HP yang terdaftar di sistem.\n"
            f"Contoh: 08123456789"
        )
        context.user_data['waiting_hp'] = True

    conn.close()

async def cek(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)

    conn = get_db()
    warga = conn.execute('SELECT * FROM warga WHERE telegram_chat_id = ?', (chat_id,)).fetchone()

    if not warga:
        await update.message.reply_text(
            "⚠️ Akun kamu belum terhubung.\n\nKetik /start untuk menghubungkan akun."
        )
        conn.close()
        return

    paket_list = conn.execute('''
        SELECT * FROM paket WHERE warga_id = ? AND status = 'belum_diambil'
        ORDER BY waktu_masuk DESC
    ''', (warga['id'],)).fetchall()

    conn.close()

    if not paket_list:
        await update.message.reply_text(
            f"📭 Halo {warga['nama']}!\n\nTidak ada paket yang menunggu untuk diambil."
        )
    else:
        pesan = f"📦 Halo {warga['nama']}!\n\nPaket menunggu: {len(paket_list)}\n\n"
        for i, p in enumerate(paket_list, 1):
            pesan += f"{i}. Masuk: {p['waktu_masuk'][:16]}"
            if p['keterangan']:
                pesan += f" ({p['keterangan']})"
            pesan += "\n"
        pesan += "\nSegera ambil paketmu di Pos Asrama! 🙏"
        await update.message.reply_text(pesan)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    text = update.message.text.strip()

    # Kalau lagi nunggu nomor HP
    if context.user_data.get('waiting_hp'):
        conn = get_db()
        warga = conn.execute('SELECT * FROM warga WHERE no_hp = ?', (text,)).fetchone()

        if warga:
            # Hubungkan chat_id ke akun warga
            conn.execute('UPDATE warga SET telegram_chat_id = ? WHERE id = ?', (chat_id, warga['id']))
            conn.commit()
            conn.close()
            context.user_data['waiting_hp'] = False

            await update.message.reply_text(
                f"✅ Berhasil terhubung!\n\n"
                f"Halo {warga['nama']} ({warga['blok']} - Kamar {warga['nomor_kamar']})!\n\n"
                f"Kamu akan otomatis dapat notifikasi kalau paket datang.\n"
                f"Ketik /cek untuk cek status paket kapanpun."
            )
        else:
            conn.close()
            await update.message.reply_text(
                "⚠️ Nomor HP tidak ditemukan di sistem.\n\n"
                "Pastikan kamu sudah daftar di website terlebih dahulu.\n"
                "Coba kirim nomor HP kamu lagi."
            )
    else:
        await update.message.reply_text(
            "Ketik /start untuk menghubungkan akun\n"
            "Ketik /cek untuk cek status paket"
        )

def main():
    from telegram.ext import MessageHandler, filters

    print("🤖 Bot Telegram aktif...")
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cek", cek))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    app.run_polling()

if __name__ == '__main__':
    main()
