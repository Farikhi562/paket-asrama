from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_file
import csv
import difflib
import io
import os
import re
import secrets
import sqlite3
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from werkzeug.utils import secure_filename

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IS_VERCEL = bool(os.getenv('VERCEL') or os.getenv('AWS_LAMBDA_FUNCTION_NAME'))


def load_env_file(path='.env'):
    if not os.path.exists(path):
        return
    with open(path, encoding='utf-8') as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


load_env_file()
app.secret_key = os.getenv('APP_SECRET_KEY', 'paketasrama2024secretkey')

# ===================== KONFIGURASI =====================
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN', 'ISI_TOKEN_BOT_KAMU')
WHATSAPP_API_URL = os.getenv('WHATSAPP_API_URL', '')
WHATSAPP_API_TOKEN = os.getenv('WHATSAPP_API_TOKEN', '')
TRACKING_API_URL = os.getenv('TRACKING_API_URL', '')
TRACKING_API_TOKEN = os.getenv('TRACKING_API_TOKEN', '')
AI_AUTO_REPLY_LIMIT = int(os.getenv('AI_AUTO_REPLY_LIMIT', '5'))
try:
    APP_TZ = ZoneInfo('Asia/Jakarta')
except ZoneInfoNotFoundError:
    APP_TZ = timezone(timedelta(hours=7), name='WIB')

UPLOAD_FOLDER = (
    os.path.join(tempfile.gettempdir(), 'paket_asrama_uploads')
    if IS_VERCEL
    else os.path.join(BASE_DIR, 'static', 'uploads', 'paket')
)
ALLOWED_IMAGE_EXTENSIONS = {'jpg', 'jpeg', 'png', 'webp'}
DB_PATH = (
    os.path.join(tempfile.gettempdir(), 'paket_asrama.db')
    if IS_VERCEL
    else os.path.join(BASE_DIR, 'database.db')
)
LAST_MAINTENANCE_AT = None
# ======================================================


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now_wib():
    return datetime.now(APP_TZ).replace(tzinfo=None)


def sql_dt(value=None):
    return (value or now_wib()).strftime('%Y-%m-%d %H:%M:%S')


def ensure_column(conn, table, column, column_type):
    columns = [row['name'] for row in conn.execute(f'PRAGMA table_info({table})').fetchall()]
    if column not in columns:
        conn.execute(f'ALTER TABLE {table} ADD COLUMN {column} {column_type}')
        conn.commit()


def init_db():
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS warga (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            no_hp TEXT UNIQUE NOT NULL,
            blok TEXT NOT NULL,
            nomor_kamar TEXT NOT NULL,
            telegram_chat_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS petugas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            no_hp TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS paket (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warga_id INTEGER NOT NULL,
            petugas_id INTEGER,
            keterangan TEXT,
            status TEXT DEFAULT 'belum_diambil',
            waktu_masuk TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            waktu_diambil TIMESTAMP,
            diambil_oleh INTEGER,
            FOREIGN KEY (warga_id) REFERENCES warga(id),
            FOREIGN KEY (petugas_id) REFERENCES petugas(id),
            FOREIGN KEY (diambil_oleh) REFERENCES petugas(id)
        );

        CREATE TABLE IF NOT EXISTS catatan_shift (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            petugas_id INTEGER NOT NULL,
            isi TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (petugas_id) REFERENCES petugas(id)
        );

        CREATE TABLE IF NOT EXISTS catatan_warga (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warga_id INTEGER NOT NULL,
            paket_id INTEGER,
            isi TEXT NOT NULL,
            status TEXT DEFAULT 'baru',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (warga_id) REFERENCES warga(id),
            FOREIGN KEY (paket_id) REFERENCES paket(id)
        );

        CREATE TABLE IF NOT EXISTS rating_pelayanan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warga_id INTEGER NOT NULL,
            paket_id INTEGER,
            rating INTEGER NOT NULL,
            komentar TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (warga_id) REFERENCES warga(id),
            FOREIGN KEY (paket_id) REFERENCES paket(id)
        );

        CREATE TABLE IF NOT EXISTS otp_login (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_hp TEXT NOT NULL,
            kode TEXT NOT NULL,
            expires_at TIMESTAMP NOT NULL,
            used_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS rekap_harian (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal TEXT UNIQUE NOT NULL,
            paket_masuk INTEGER DEFAULT 0,
            paket_keluar INTEGER DEFAULT 0,
            belum_diambil INTEGER DEFAULT 0,
            isi TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            sent_at TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS broadcast_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            petugas_id INTEGER,
            judul TEXT NOT NULL,
            isi TEXT NOT NULL,
            total_target INTEGER DEFAULT 0,
            total_terkirim INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (petugas_id) REFERENCES petugas(id)
        );

        CREATE TABLE IF NOT EXISTS ai_chat_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            tanggal TEXT NOT NULL,
            count INTEGER DEFAULT 0,
            UNIQUE(chat_id, tanggal)
        );
    ''')

    ensure_column(conn, 'warga', 'active', 'INTEGER DEFAULT 1')
    ensure_column(conn, 'warga', 'whatsapp_verified_at', 'TIMESTAMP')
    ensure_column(conn, 'petugas', 'telegram_chat_id', 'TEXT')
    ensure_column(conn, 'paket', 'petugas_id', 'INTEGER')
    ensure_column(conn, 'paket', 'diambil_oleh', 'INTEGER')
    ensure_column(conn, 'paket', 'foto_path', 'TEXT')
    ensure_column(conn, 'paket', 'resi', 'TEXT')
    ensure_column(conn, 'paket', 'kurir', 'TEXT')
    ensure_column(conn, 'paket', 'tracking_status', 'TEXT')
    ensure_column(conn, 'paket', 'tracking_checked_at', 'TIMESTAMP')
    ensure_column(conn, 'paket', 'reminder_sent_at', 'TIMESTAMP')

    try:
        conn.execute(
            "INSERT INTO petugas (nama, no_hp, password) VALUES (?, ?, ?)",
            ('Petugas Pos', '08000000000', 'admin123')
        )
        conn.commit()
    except sqlite3.IntegrityError:
        pass

    conn.close()


def is_operational_hours():
    current = datetime.now(APP_TZ).time()
    return current >= datetime.strptime('06:00', '%H:%M').time() and current <= datetime.strptime('17:00', '%H:%M').time()


def allowed_image(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def save_uploaded_photo(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_image(file_storage.filename):
        raise ValueError('Format foto harus JPG, PNG, atau WEBP.')
    filename = secure_filename(file_storage.filename)
    ext = filename.rsplit('.', 1)[1].lower()
    final_name = f"{uuid.uuid4().hex}.{ext}"
    target = os.path.join(UPLOAD_FOLDER, final_name)
    file_storage.save(target)
    if IS_VERCEL:
        return target
    return f"uploads/paket/{final_name}"


def kirim_notif_telegram(chat_id, pesan):
    if not chat_id or TELEGRAM_TOKEN == 'ISI_TOKEN_BOT_KAMU':
        return False
    try:
        url = f'https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage'
        data = {'chat_id': chat_id, 'text': pesan, 'parse_mode': 'HTML'}
        r = requests.post(url, data=data, timeout=7)
        return r.status_code == 200
    except requests.RequestException:
        return False


def kirim_whatsapp(no_hp, pesan):
    if not WHATSAPP_API_URL or not WHATSAPP_API_TOKEN:
        app.logger.info('WhatsApp belum dikonfigurasi. Pesan untuk %s: %s', no_hp, pesan)
        return False
    try:
        headers = {'Authorization': f'Bearer {WHATSAPP_API_TOKEN}'}
        payload = {'to': no_hp, 'message': pesan}
        r = requests.post(WHATSAPP_API_URL, json=payload, headers=headers, timeout=10)
        return 200 <= r.status_code < 300
    except requests.RequestException:
        return False


def cek_status_resi(resi, kurir=''):
    resi = (resi or '').strip()
    if not resi:
        return ''

    if TRACKING_API_URL and TRACKING_API_TOKEN:
        try:
            headers = {'Authorization': f'Bearer {TRACKING_API_TOKEN}'}
            params = {'resi': resi, 'kurir': kurir}
            r = requests.get(TRACKING_API_URL, params=params, headers=headers, timeout=10)
            if r.ok:
                data = r.json()
                return data.get('status') or data.get('message') or 'Status resi berhasil diperbarui.'
        except (requests.RequestException, ValueError):
            pass

    last_digit = next((char for char in reversed(resi) if char.isdigit()), '0')
    variants = [
        'Simulasi: resi tercatat, paket sedang diproses kurir.',
        'Simulasi: paket dalam perjalanan menuju area asrama.',
        'Simulasi: paket sudah tiba di hub terdekat.',
        'Simulasi: paket diperkirakan tiba hari ini.'
    ]
    return variants[int(last_digit) % len(variants)]


def make_daily_summary(conn, tanggal=None):
    tanggal = tanggal or now_wib().strftime('%Y-%m-%d')
    masuk = conn.execute(
        "SELECT COUNT(*) total FROM paket WHERE date(waktu_masuk) = ?",
        (tanggal,)
    ).fetchone()['total']
    keluar = conn.execute(
        "SELECT COUNT(*) total FROM paket WHERE date(waktu_diambil) = ?",
        (tanggal,)
    ).fetchone()['total']
    belum = conn.execute(
        "SELECT COUNT(*) total FROM paket WHERE status = 'belum_diambil'",
    ).fetchone()['total']
    isi = (
        f"Rekap {tanggal}: {masuk} paket masuk, {keluar} paket keluar/diambil, "
        f"{belum} paket masih menunggu di pos."
    )
    conn.execute('''
        INSERT INTO rekap_harian (tanggal, paket_masuk, paket_keluar, belum_diambil, isi)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(tanggal) DO UPDATE SET
            paket_masuk = excluded.paket_masuk,
            paket_keluar = excluded.paket_keluar,
            belum_diambil = excluded.belum_diambil,
            isi = excluded.isi
    ''', (tanggal, masuk, keluar, belum, isi))
    conn.commit()
    return conn.execute('SELECT * FROM rekap_harian WHERE tanggal = ?', (tanggal,)).fetchone()


def run_maintenance(force=False):
    global LAST_MAINTENANCE_AT
    current = now_wib()
    if not force and LAST_MAINTENANCE_AT and current - LAST_MAINTENANCE_AT < timedelta(hours=1):
        return

    conn = get_db()
    reminder_cutoff = current - timedelta(hours=24)
    packages = conn.execute('''
        SELECT p.*, w.nama, w.telegram_chat_id, w.no_hp
        FROM paket p JOIN warga w ON p.warga_id = w.id
        WHERE p.status = 'belum_diambil'
          AND p.waktu_masuk <= ?
          AND p.reminder_sent_at IS NULL
    ''', (sql_dt(reminder_cutoff),)).fetchall()

    for paket in packages:
        pesan = (
            f"Halo {paket['nama']}, paket #{paket['id']} sudah lebih dari 24 jam "
            f"menunggu di Pos Asrama. Jam operasional pos 06.00-17.00 WIB."
        )
        telegram_ok = kirim_notif_telegram(paket['telegram_chat_id'], pesan)
        whatsapp_ok = kirim_whatsapp(paket['no_hp'], pesan)
        if telegram_ok or whatsapp_ok or (TELEGRAM_TOKEN == 'ISI_TOKEN_BOT_KAMU' and not WHATSAPP_API_URL):
            conn.execute(
                'UPDATE paket SET reminder_sent_at = ? WHERE id = ?',
                (sql_dt(current), paket['id'])
            )

    delete_cutoff = current - timedelta(days=30)
    old_packages = conn.execute('''
        SELECT id FROM paket
        WHERE status = 'sudah_diambil' AND waktu_diambil IS NOT NULL AND waktu_diambil <= ?
    ''', (sql_dt(delete_cutoff),)).fetchall()
    old_ids = [row['id'] for row in old_packages]
    if old_ids:
        placeholders = ','.join('?' for _ in old_ids)
        conn.execute(f'DELETE FROM rating_pelayanan WHERE paket_id IN ({placeholders})', old_ids)
        conn.execute(f'DELETE FROM catatan_warga WHERE paket_id IN ({placeholders})', old_ids)
        conn.execute(f'DELETE FROM paket WHERE id IN ({placeholders})', old_ids)

    make_daily_summary(conn)
    conn.commit()
    conn.close()
    LAST_MAINTENANCE_AT = current


@app.before_request
def maintenance_before_request():
    if request.endpoint != 'static':
        run_maintenance()


def require_petugas():
    return session.get('role') == 'petugas'


def require_warga():
    return session.get('role') == 'warga'


def normalize_phone(value):
    return re.sub(r'\D+', '', value or '')


def find_warga_candidates(conn, text, limit=6):
    text = (text or '').lower()
    warga_list = conn.execute(
        "SELECT id, nama, blok, nomor_kamar, no_hp FROM warga WHERE active = 1 ORDER BY nama"
    ).fetchall()
    scored = []
    for warga in warga_list:
        haystack = f"{warga['nama']} {warga['blok']} {warga['nomor_kamar']} {warga['no_hp']}".lower()
        score = difflib.SequenceMatcher(None, text, haystack).ratio()
        if warga['nama'].lower() in text:
            score += 0.5
        if str(warga['nomor_kamar']).lower() in text:
            score += 0.25
        scored.append((score, warga))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [dict(warga) | {'score': round(score, 2)} for score, warga in scored[:limit] if score > 0.12]


# ===================== ROUTES UMUM =====================

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/login', methods=['POST'])
def login():
    no_hp = request.form.get('no_hp')
    role = request.form.get('role')
    conn = get_db()

    if role == 'warga':
        user = conn.execute(
            'SELECT * FROM warga WHERE no_hp = ? AND active = 1',
            (no_hp,)
        ).fetchone()
        if not user:
            conn.close()
            return render_template('index.html', error='Nomor HP tidak terdaftar sebagai warga aktif.')

        kode_input = (request.form.get('otp_code') or '').strip()
        if not kode_input:
            kode = f"{secrets.randbelow(1000000):06d}"
            expires_at = sql_dt(now_wib() + timedelta(minutes=5))
            conn.execute(
                'INSERT INTO otp_login (no_hp, kode, expires_at) VALUES (?, ?, ?)',
                (no_hp, kode, expires_at)
            )
            conn.commit()
            conn.close()
            pesan = f"Kode OTP PaketAsrama kamu: {kode}. Berlaku 5 menit."
            sent = kirim_whatsapp(no_hp, pesan)
            info = 'OTP dikirim via WhatsApp.' if sent else f'Mode demo: OTP warga adalah {kode}.'
            return render_template('index.html', otp_required=True, otp_no_hp=no_hp, success=info)

        otp = conn.execute('''
            SELECT * FROM otp_login
            WHERE no_hp = ? AND kode = ? AND used_at IS NULL AND expires_at >= ?
            ORDER BY created_at DESC LIMIT 1
        ''', (no_hp, kode_input, sql_dt())).fetchone()
        if not otp:
            conn.close()
            return render_template('index.html', otp_required=True, otp_no_hp=no_hp, error='OTP salah atau sudah kedaluwarsa.')

        conn.execute('UPDATE otp_login SET used_at = ? WHERE id = ?', (sql_dt(), otp['id']))
        conn.execute('UPDATE warga SET whatsapp_verified_at = ? WHERE id = ?', (sql_dt(), user['id']))
        conn.commit()
        session['user_id'] = user['id']
        session['role'] = 'warga'
        session['nama'] = user['nama']
        conn.close()
        return redirect(url_for('dashboard_warga'))

    if role == 'petugas':
        password = request.form.get('password')
        user = conn.execute(
            'SELECT * FROM petugas WHERE no_hp = ? AND password = ?',
            (no_hp, password)
        ).fetchone()
        if user:
            session['user_id'] = user['id']
            session['role'] = 'petugas'
            session['nama'] = user['nama']
            conn.close()
            return redirect(url_for('dashboard_petugas'))
        conn.close()
        return render_template('index.html', error='Nomor HP atau password salah.')

    conn.close()
    return redirect(url_for('index'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/daftar', methods=['GET', 'POST'])
def daftar():
    if request.method == 'POST':
        nama = (request.form.get('nama') or '').strip()
        no_hp = (request.form.get('no_hp') or '').strip()
        blok = (request.form.get('blok') or '').strip()
        nomor_kamar = (request.form.get('nomor_kamar') or '').strip()

        conn = get_db()
        try:
            conn.execute(
                'INSERT INTO warga (nama, no_hp, blok, nomor_kamar, active) VALUES (?, ?, ?, ?, 1)',
                (nama, no_hp, blok, nomor_kamar)
            )
            conn.commit()
            conn.close()
            return render_template('daftar.html', success='Pendaftaran berhasil! Silakan login.')
        except sqlite3.IntegrityError:
            conn.close()
            return render_template('daftar.html', error='Nomor HP sudah terdaftar.')

    return render_template('daftar.html')


# ===================== ROUTES WARGA =====================

@app.route('/warga')
def dashboard_warga():
    if not require_warga():
        return redirect(url_for('index'))

    conn = get_db()
    warga = conn.execute('SELECT * FROM warga WHERE id = ?', (session['user_id'],)).fetchone()
    paket_list = conn.execute('''
        SELECT p.*,
               r.rating AS rating_nilai,
               r.komentar AS rating_komentar
        FROM paket p
        LEFT JOIN rating_pelayanan r ON r.paket_id = p.id AND r.warga_id = p.warga_id
        WHERE p.warga_id = ?
        ORDER BY p.waktu_masuk DESC LIMIT 50
    ''', (session['user_id'],)).fetchall()
    catatan_list = conn.execute('''
        SELECT * FROM catatan_warga
        WHERE warga_id = ?
        ORDER BY created_at DESC LIMIT 8
    ''', (session['user_id'],)).fetchall()
    conn.close()

    return render_template(
        'dashboard_warga.html',
        warga=warga,
        paket_list=paket_list,
        catatan_list=catatan_list
    )


@app.route('/warga/konfirmasi/<int:paket_id>', methods=['POST'])
def konfirmasi_ambil(paket_id):
    if not require_warga():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    conn.execute('''
        UPDATE paket SET status = 'sudah_diambil', waktu_diambil = ?
        WHERE id = ? AND warga_id = ?
    ''', (sql_dt(), paket_id, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/warga/simpan-telegram', methods=['POST'])
def simpan_telegram():
    if not require_warga():
        return jsonify({'error': 'Unauthorized'}), 401

    chat_id = request.form.get('chat_id')
    conn = get_db()
    conn.execute('UPDATE warga SET telegram_chat_id = ? WHERE id = ?', (chat_id, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Chat ID Telegram berhasil disimpan!'})


@app.route('/warga/catatan', methods=['POST'])
def tambah_catatan_warga():
    if not require_warga():
        return jsonify({'error': 'Unauthorized'}), 401

    isi = (request.form.get('isi') or '').strip()
    paket_id = request.form.get('paket_id') or None
    if len(isi) < 3:
        return jsonify({'error': 'Catatan terlalu pendek.'}), 400

    conn = get_db()
    conn.execute(
        'INSERT INTO catatan_warga (warga_id, paket_id, isi) VALUES (?, ?, ?)',
        (session['user_id'], paket_id, isi)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Catatan berhasil dikirim ke petugas.'})


@app.route('/warga/lacak-resi', methods=['POST'])
def warga_lacak_resi():
    if not require_warga():
        return jsonify({'error': 'Unauthorized'}), 401

    resi = (request.form.get('resi') or '').strip()
    kurir = (request.form.get('kurir') or '').strip()
    if len(resi) < 5:
        return jsonify({'error': 'Nomor resi terlalu pendek.'}), 400

    return jsonify({'success': True, 'status': cek_status_resi(resi, kurir)})


@app.route('/warga/rating', methods=['POST'])
def rating_pelayanan():
    if not require_warga():
        return jsonify({'error': 'Unauthorized'}), 401

    paket_id = request.form.get('paket_id')
    rating = int(request.form.get('rating') or 0)
    komentar = (request.form.get('komentar') or '').strip()
    if rating < 1 or rating > 5:
        return jsonify({'error': 'Rating harus 1 sampai 5.'}), 400

    conn = get_db()
    paket = conn.execute(
        "SELECT * FROM paket WHERE id = ? AND warga_id = ? AND status = 'sudah_diambil'",
        (paket_id, session['user_id'])
    ).fetchone()
    if not paket:
        conn.close()
        return jsonify({'error': 'Paket selesai tidak ditemukan.'}), 404

    existing = conn.execute(
        'SELECT id FROM rating_pelayanan WHERE paket_id = ? AND warga_id = ?',
        (paket_id, session['user_id'])
    ).fetchone()
    if existing:
        conn.execute(
            'UPDATE rating_pelayanan SET rating = ?, komentar = ?, created_at = ? WHERE id = ?',
            (rating, komentar, sql_dt(), existing['id'])
        )
    else:
        conn.execute(
            'INSERT INTO rating_pelayanan (warga_id, paket_id, rating, komentar) VALUES (?, ?, ?, ?)',
            (session['user_id'], paket_id, rating, komentar)
        )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Terima kasih, rating tersimpan.'})


# ===================== ROUTES PETUGAS =====================

@app.route('/petugas')
def dashboard_petugas():
    if not require_petugas():
        return redirect(url_for('index'))

    conn = get_db()
    paket_list = conn.execute('''
        SELECT p.*, w.nama, w.blok, w.nomor_kamar,
               pet.nama AS petugas_nama,
               ambil.nama AS diambil_oleh_nama
        FROM paket p JOIN warga w ON p.warga_id = w.id
        LEFT JOIN petugas pet ON p.petugas_id = pet.id
        LEFT JOIN petugas ambil ON p.diambil_oleh = ambil.id
        ORDER BY p.waktu_masuk DESC LIMIT 120
    ''').fetchall()
    warga_list = conn.execute('SELECT * FROM warga WHERE active = 1 ORDER BY blok, nomor_kamar, nama').fetchall()
    petugas_list = conn.execute('SELECT id, nama, no_hp FROM petugas ORDER BY nama').fetchall()
    shift_notes = conn.execute('''
        SELECT c.*, p.nama AS petugas_nama
        FROM catatan_shift c JOIN petugas p ON c.petugas_id = p.id
        ORDER BY c.created_at DESC LIMIT 8
    ''').fetchall()
    catatan_warga = conn.execute('''
        SELECT c.*, w.nama, w.blok, w.nomor_kamar
        FROM catatan_warga c JOIN warga w ON c.warga_id = w.id
        ORDER BY c.created_at DESC LIMIT 10
    ''').fetchall()
    daily_summary = make_daily_summary(conn)
    avg_rating = conn.execute('SELECT ROUND(AVG(rating), 1) nilai FROM rating_pelayanan').fetchone()['nilai']
    rating_count = conn.execute('SELECT COUNT(*) total FROM rating_pelayanan').fetchone()['total']
    conn.close()

    return render_template(
        'dashboard_petugas.html',
        paket_list=paket_list,
        warga_list=warga_list,
        petugas_list=petugas_list,
        shift_notes=shift_notes,
        catatan_warga=catatan_warga,
        daily_summary=daily_summary,
        avg_rating=avg_rating,
        rating_count=rating_count,
        operational_open=is_operational_hours()
    )


@app.route('/petugas/input-paket', methods=['POST'])
def input_paket():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401
    if not is_operational_hours():
        return jsonify({'error': 'Input paket hanya dibuka pada jam operasional 06.00-17.00 WIB.'}), 403

    warga_id = request.form.get('warga_id')
    keterangan = request.form.get('keterangan', '')
    resi = (request.form.get('resi') or '').strip()
    kurir = (request.form.get('kurir') or '').strip()

    try:
        foto_path = save_uploaded_photo(request.files.get('foto_paket'))
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    conn = get_db()
    warga = conn.execute('SELECT * FROM warga WHERE id = ? AND active = 1', (warga_id,)).fetchone()
    if not warga:
        conn.close()
        return jsonify({'error': 'Warga tidak ditemukan'}), 404

    tracking_status = cek_status_resi(resi, kurir) if resi else ''
    conn.execute('''
        INSERT INTO paket
            (warga_id, petugas_id, keterangan, foto_path, resi, kurir, tracking_status, tracking_checked_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        warga_id,
        session['user_id'],
        keterangan,
        foto_path,
        resi,
        kurir,
        tracking_status,
        sql_dt() if resi else None
    ))
    conn.commit()

    if warga['telegram_chat_id']:
        waktu = now_wib().strftime('%d/%m/%Y %H:%M')
        pesan = (
            f"<b>PAKET MASUK</b>\n\n"
            f"Halo <b>{warga['nama']}</b>, paket kamu sudah tiba di Pos Asrama.\n\n"
            f"<b>Blok:</b> {warga['blok']}\n"
            f"<b>Kamar:</b> {warga['nomor_kamar']}\n"
            f"<b>Waktu:</b> {waktu} WIB\n"
            f"<b>Keterangan:</b> {keterangan if keterangan else 'Tidak ada'}\n"
            f"<b>Jam pos:</b> 06.00-17.00 WIB\n\n"
            f"Silakan ambil paketmu di Pos Asrama."
        )
        kirim_notif_telegram(warga['telegram_chat_id'], pesan)

    conn.close()
    return jsonify({'success': True, 'message': f'Paket untuk {warga["nama"]} berhasil dicatat!'})


@app.route('/petugas/konfirmasi/<int:paket_id>', methods=['POST'])
def petugas_konfirmasi_ambil(paket_id):
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    paket = conn.execute('SELECT * FROM paket WHERE id = ?', (paket_id,)).fetchone()
    if not paket:
        conn.close()
        return jsonify({'error': 'Paket tidak ditemukan'}), 404

    conn.execute('''
        UPDATE paket
        SET status = 'sudah_diambil', waktu_diambil = ?, diambil_oleh = ?
        WHERE id = ?
    ''', (sql_dt(), session['user_id'], paket_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/petugas/catatan-shift', methods=['POST'])
def tambah_catatan_shift():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    isi = (request.form.get('isi') or '').strip()
    if len(isi) < 3:
        return jsonify({'error': 'Catatan terlalu pendek'}), 400

    conn = get_db()
    conn.execute(
        'INSERT INTO catatan_shift (petugas_id, isi) VALUES (?, ?)',
        (session['user_id'], isi)
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Catatan shift tersimpan.'})


@app.route('/petugas/tambah-petugas', methods=['POST'])
def tambah_petugas():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    nama = (request.form.get('nama') or '').strip()
    no_hp = (request.form.get('no_hp') or '').strip()
    password = request.form.get('password') or ''

    if not nama or not no_hp or len(password) < 6:
        return jsonify({'error': 'Nama, nomor HP, dan password minimal 6 karakter wajib diisi.'}), 400

    conn = get_db()
    try:
        conn.execute(
            'INSERT INTO petugas (nama, no_hp, password) VALUES (?, ?, ?)',
            (nama, no_hp, password)
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'error': 'Nomor HP petugas sudah terdaftar.'}), 409

    conn.close()
    return jsonify({'success': True, 'message': f'Akun petugas {nama} berhasil dibuat.'})


@app.route('/petugas/ganti-password', methods=['POST'])
def ganti_password_petugas():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    password_lama = request.form.get('password_lama') or ''
    password_baru = request.form.get('password_baru') or ''
    if len(password_baru) < 6:
        return jsonify({'error': 'Password baru minimal 6 karakter.'}), 400

    conn = get_db()
    petugas = conn.execute(
        'SELECT * FROM petugas WHERE id = ? AND password = ?',
        (session['user_id'], password_lama)
    ).fetchone()
    if not petugas:
        conn.close()
        return jsonify({'error': 'Password lama salah.'}), 400

    conn.execute('UPDATE petugas SET password = ? WHERE id = ?', (password_baru, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Password petugas berhasil diganti.'})


@app.route('/petugas/tambah-warga', methods=['POST'])
def tambah_warga_petugas():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    nama = (request.form.get('nama') or '').strip()
    no_hp = (request.form.get('no_hp') or '').strip()
    blok = (request.form.get('blok') or '').strip()
    nomor_kamar = (request.form.get('nomor_kamar') or '').strip()
    if not all([nama, no_hp, blok, nomor_kamar]):
        return jsonify({'error': 'Semua data warga wajib diisi.'}), 400

    conn = get_db()
    try:
        conn.execute(
            'INSERT INTO warga (nama, no_hp, blok, nomor_kamar, active) VALUES (?, ?, ?, ?, 1)',
            (nama, no_hp, blok, nomor_kamar)
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'error': 'Nomor HP warga sudah terdaftar.'}), 409
    conn.close()
    return jsonify({'success': True, 'message': f'Warga {nama} berhasil ditambahkan.'})


@app.route('/petugas/hapus-warga/<int:warga_id>', methods=['POST'])
def hapus_warga_petugas(warga_id):
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    pending = conn.execute(
        "SELECT COUNT(*) total FROM paket WHERE warga_id = ? AND status = 'belum_diambil'",
        (warga_id,)
    ).fetchone()['total']
    if pending:
        conn.close()
        return jsonify({'error': 'Warga masih punya paket yang belum diambil.'}), 400

    conn.execute('UPDATE warga SET active = 0 WHERE id = ?', (warga_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Akun warga dinonaktifkan.'})


@app.route('/petugas/cari-warga')
def cari_warga():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    q = request.args.get('q', '')
    conn = get_db()
    warga_list = conn.execute('''
        SELECT id, nama, blok, nomor_kamar, no_hp FROM warga
        WHERE active = 1 AND (nama LIKE ? OR nomor_kamar LIKE ? OR blok LIKE ? OR no_hp LIKE ?)
        LIMIT 10
    ''', (f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%')).fetchall()
    conn.close()

    return jsonify([dict(w) for w in warga_list])


@app.route('/petugas/scan-label', methods=['POST'])
def scan_label():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    label_text = (request.form.get('label_text') or '').strip()
    file_storage = request.files.get('foto_label')
    filename_hint = file_storage.filename if file_storage and file_storage.filename else ''
    text = f'{label_text} {filename_hint}'.strip()
    if not text:
        return jsonify({'error': 'Tambahkan foto label atau teks label untuk dibaca.'}), 400

    conn = get_db()
    candidates = find_warga_candidates(conn, text)
    conn.close()
    return jsonify({
        'success': True,
        'message': 'AI helper menemukan kandidat warga. Pilih yang paling tepat.',
        'candidates': candidates
    })


@app.route('/petugas/kirim-pengingat/<int:paket_id>', methods=['POST'])
def kirim_pengingat_manual(paket_id):
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    paket = conn.execute('''
        SELECT p.*, w.nama, w.no_hp, w.telegram_chat_id
        FROM paket p JOIN warga w ON p.warga_id = w.id
        WHERE p.id = ? AND p.status = 'belum_diambil'
    ''', (paket_id,)).fetchone()
    if not paket:
        conn.close()
        return jsonify({'error': 'Paket aktif tidak ditemukan.'}), 404

    pesan = (
        f"Halo {paket['nama']}, paket #{paket['id']} masih menunggu di Pos Asrama. "
        f"Jam operasional 06.00-17.00 WIB."
    )
    telegram_ok = kirim_notif_telegram(paket['telegram_chat_id'], pesan)
    whatsapp_ok = kirim_whatsapp(paket['no_hp'], pesan)
    conn.execute('UPDATE paket SET reminder_sent_at = ? WHERE id = ?', (sql_dt(), paket_id))
    conn.commit()
    conn.close()
    return jsonify({
        'success': True,
        'message': 'Pengingat diproses.' if (telegram_ok or whatsapp_ok) else 'Pengingat disimpan. Provider notifikasi belum dikonfigurasi.'
    })


@app.route('/petugas/export-paket')
def export_paket():
    if not require_petugas():
        return redirect(url_for('index'))

    tanggal_mulai = request.args.get('mulai') or ''
    tanggal_selesai = request.args.get('selesai') or ''
    where = []
    params = []
    if tanggal_mulai:
        where.append('date(p.waktu_masuk) >= ?')
        params.append(tanggal_mulai)
    if tanggal_selesai:
        where.append('date(p.waktu_masuk) <= ?')
        params.append(tanggal_selesai)
    where_sql = 'WHERE ' + ' AND '.join(where) if where else ''

    conn = get_db()
    rows = conn.execute(f'''
        SELECT p.id, w.nama, w.blok, w.nomor_kamar, p.status, p.waktu_masuk, p.waktu_diambil,
               p.keterangan, p.resi, p.kurir, p.tracking_status
        FROM paket p JOIN warga w ON p.warga_id = w.id
        {where_sql}
        ORDER BY p.waktu_masuk DESC
    ''', params).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Nama', 'Blok', 'Kamar', 'Status', 'Waktu Masuk', 'Waktu Diambil', 'Keterangan', 'Resi', 'Kurir', 'Tracking'])
    for row in rows:
        writer.writerow([row[key] for key in row.keys()])

    data = io.BytesIO(output.getvalue().encode('utf-8-sig'))
    filename = f"export_paket_{now_wib().strftime('%Y%m%d_%H%M')}.csv"
    return send_file(data, mimetype='text/csv', as_attachment=True, download_name=filename)


@app.route('/petugas/broadcast', methods=['POST'])
def broadcast_telegram():
    if not require_petugas():
        return jsonify({'error': 'Unauthorized'}), 401

    judul = (request.form.get('judul') or '').strip()
    isi = (request.form.get('isi') or '').strip()
    if not judul or len(isi) < 5:
        return jsonify({'error': 'Judul dan isi pengumuman wajib diisi.'}), 400

    conn = get_db()
    warga_list = conn.execute(
        "SELECT nama, telegram_chat_id FROM warga WHERE active = 1 AND telegram_chat_id IS NOT NULL AND telegram_chat_id != ''"
    ).fetchall()
    sent = 0
    for warga in warga_list:
        pesan = f"<b>{judul}</b>\n\n{isi}"
        if kirim_notif_telegram(warga['telegram_chat_id'], pesan):
            sent += 1
    conn.execute('''
        INSERT INTO broadcast_log (petugas_id, judul, isi, total_target, total_terkirim)
        VALUES (?, ?, ?, ?, ?)
    ''', (session['user_id'], judul, isi, len(warga_list), sent))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f'Broadcast diproses ke {sent}/{len(warga_list)} warga Telegram.'})


@app.route('/api/paket-aktif')
def paket_aktif():
    if session.get('role') not in ['warga', 'petugas']:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if session['role'] == 'warga':
        count = conn.execute('''
            SELECT COUNT(*) as total FROM paket
            WHERE warga_id = ? AND status = 'belum_diambil'
        ''', (session['user_id'],)).fetchone()['total']
    else:
        count = conn.execute("SELECT COUNT(*) as total FROM paket WHERE status = 'belum_diambil'").fetchone()['total']
    conn.close()

    return jsonify({'count': count})


# ===================== TELEGRAM BOT WEBHOOK =====================

def telegram_ai_answer(conn, chat_id, text):
    today = now_wib().strftime('%Y-%m-%d')
    usage = conn.execute(
        'SELECT count FROM ai_chat_usage WHERE chat_id = ? AND tanggal = ?',
        (chat_id, today)
    ).fetchone()
    count = usage['count'] if usage else 0
    if count >= AI_AUTO_REPLY_LIMIT:
        return 'Limit tanya jawab otomatis hari ini sudah habis. Silakan hubungi petugas pos.'

    if usage:
        conn.execute(
            'UPDATE ai_chat_usage SET count = count + 1 WHERE chat_id = ? AND tanggal = ?',
            (chat_id, today)
        )
    else:
        conn.execute(
            'INSERT INTO ai_chat_usage (chat_id, tanggal, count) VALUES (?, ?, 1)',
            (chat_id, today)
        )
    conn.commit()

    lower = text.lower()
    if 'jam' in lower or 'buka' in lower:
        return 'Jam operasional Pos Asrama adalah 06.00-17.00 WIB.'
    if 'ambil' in lower:
        return 'Ambil paket dengan menyebutkan nama dan nomor kamar ke petugas pos.'
    if 'resi' in lower:
        return 'Cek resi bisa dilakukan dari dashboard warga pada menu Lacak Resi.'
    if 'catatan' in lower or 'pesan' in lower:
        return 'Warga bisa menitip catatan dari dashboard, misalnya "tolong simpankan dulu".'
    return 'Saya bisa bantu info jam operasional, cara ambil paket, cek resi, dan catatan untuk petugas.'


@app.route('/telegram/webhook', methods=['POST'])
def telegram_webhook():
    data = request.get_json(silent=True) or {}
    message = data.get('message') or {}
    chat = message.get('chat') or {}
    chat_id = str(chat.get('id') or '')
    text = (message.get('text') or '').strip()
    if not chat_id or not text:
        return jsonify({'ok': True})

    conn = get_db()
    if text.startswith('/start'):
        reply = f'Chat ID kamu: {chat_id}. Simpan ID ini di dashboard PaketAsrama.'
    elif 'paket' in text.lower():
        warga = conn.execute('SELECT * FROM warga WHERE telegram_chat_id = ? AND active = 1', (chat_id,)).fetchone()
        if warga:
            count = conn.execute(
                "SELECT COUNT(*) total FROM paket WHERE warga_id = ? AND status = 'belum_diambil'",
                (warga['id'],)
            ).fetchone()['total']
            reply = f'Halo {warga["nama"]}, ada {count} paket yang belum diambil.'
        else:
            reply = 'Telegram belum terhubung ke akun warga. Simpan Chat ID ini di dashboard.'
    else:
        reply = telegram_ai_answer(conn, chat_id, text)
    conn.close()
    kirim_notif_telegram(chat_id, reply)
    return jsonify({'ok': True})


init_db()


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
