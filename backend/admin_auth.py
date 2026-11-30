"""Local accounts, permission checks and revocable sessions."""
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import time
from contextlib import contextmanager

from flask import g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash
from database import connect_database, is_postgres_target, resolve_database_target
from google_auth import register_google_routes
from member_accounts import (SCHEMA, allow_attempt, begin_member_write, create_member, find_member,
                             member_blocked, member_fields, normalize_email, public_member, record_member_action,
                             register_member_management)

COOKIE_NAME = 'smartoffice_admin'
SESSION_SECONDS = 8 * 60 * 60
PUBLIC_PATHS = frozenset({
    '/api/auth/session', '/api/auth/login', '/api/auth/register', '/api/auth/providers',
    '/api/auth/google/start', '/api/auth/google/callback', '/api/health',
})
MEMBER_READ_PATHS = frozenset({'/api/member/status', '/api/sensors/dataset', '/api/sensors/insights', '/api/sensors/history'})


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class AdminStore:
    def __init__(self, path):
        self.path = resolve_database_target(path)
        if not is_postgres_target(self.path):
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS admins (
                    username TEXT PRIMARY KEY, password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                    csrf_token TEXT NOT NULL, expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    address TEXT NOT NULL, attempted_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_login_attempts ON login_attempts(address, attempted_at);
            ''')
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        db = connect_database(self.path)
        try:
            if not db.is_postgres:
                db.execute('PRAGMA foreign_keys=ON')
            with db:
                yield db
        finally:
            db.close()

    def configured(self):
        with self.connect() as db:
            return db.execute('SELECT 1 FROM admins LIMIT 1').fetchone() is not None

    def set_admin(self, username, password):
        if not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}', username):
            raise ValueError('Nama pengguna harus 3–40 karakter: huruf, angka, titik, _ atau -.')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ValueError('Kata sandi harus sepanjang 12–128 karakter.')
        password_hash = generate_password_hash(password)
        with self.connect() as db:
            db.execute('INSERT INTO admins VALUES (?,?) ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash', (username, password_hash))
            db.execute('DELETE FROM admin_sessions WHERE username=?', (username,))

    def session(self, raw_token):
        if not raw_token or len(raw_token) > 200:
            return None
        with self.connect() as db:
            parameters = (digest(raw_token), time.time())
            row = db.execute('''SELECT s.* FROM admin_sessions s JOIN admins a ON s.username=a.username
                WHERE token_hash=? AND expires_at>?''', parameters).fetchone()
            if row:
                return {**dict(row), 'table': 'admin_sessions', 'user': {'username': row['username'], 'role': 'admin'}}
            row = db.execute('''SELECT s.*, a.email, a.name, a.status FROM member_sessions s
                JOIN member_accounts a ON a.id=s.member_id WHERE token_hash=? AND expires_at>?
                AND NOT EXISTS (SELECT 1 FROM member_blocks b WHERE b.member_id=a.id)''', parameters).fetchone()
            return {**dict(row), 'table': 'member_sessions', 'user': public_member(row)} if row else None


def register_admin_auth(app, store=None):
    default_auth_target = (
        os.environ.get('SMARTOFFICE_AUTH_DB')
        or os.environ.get('SMARTOFFICE_DATABASE_URL')
        or os.environ.get('DATABASE_URL')
        or str(Path(app.root_path) / 'instance' / 'admin_auth.db')
    )
    store = store or AdminStore(default_auth_target)
    app.extensions['admin_store'] = store
    secure_cookie = (os.environ.get('SMARTOFFICE_COOKIE_SECURE') == '1'
                     or os.environ.get('SMARTOFFICE_PUBLIC_URL', '').strip().startswith('https://'))
    app.config.setdefault('ADMIN_COOKIE_SECURE', secure_cookie)
    app.config.setdefault('ADMIN_WEB_ORIGINS', os.environ.get('SMARTOFFICE_WEB_ORIGIN', 'http://127.0.0.1:3000,http://localhost:3000').split(','))
    dummy_hash = generate_password_hash(secrets.token_urlsafe(24))

    def failure(message, status):
        return jsonify(message=message), status

    def client_address():
        return request.remote_addr or 'unknown'

    def trusted_form():
        origin = request.headers.get('Origin')
        allowed = [item.strip().rstrip('/') for item in app.config['ADMIN_WEB_ORIGINS']]
        allowed.append(request.host_url.rstrip('/'))
        allowed.append(os.environ.get('SMARTOFFICE_PUBLIC_URL', '').strip().rstrip('/'))
        return request.headers.get('X-SmartOffice-Client') == 'web' and (not origin or origin.rstrip('/') in allowed)

    def rate_limited():
        response = jsonify(message='Terlalu banyak percobaan. Coba lagi setelah 15 menit.')
        response.headers['Retry-After'] = '900'
        return response, 429

    def issue_session(db, table, identity, response):
        raw_token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        previous = request.cookies.get(COOKIE_NAME)
        now = time.time()
        for session_table in ('admin_sessions', 'member_sessions'):
            db.execute(f'DELETE FROM {session_table} WHERE expires_at<=?', (now,))
            if previous:
                db.execute(f'DELETE FROM {session_table} WHERE token_hash=?', (digest(previous),))
        db.execute(f'INSERT INTO {table} VALUES (?,?,?,?)', (digest(raw_token), identity, csrf, now + SESSION_SECONDS))
        if response.is_json:
            response = jsonify(**response.get_json(), csrf_token=csrf)
        response.set_cookie(COOKIE_NAME, raw_token, httponly=True, secure=app.config['ADMIN_COOKIE_SECURE'],
                            samesite='Lax', max_age=SESSION_SECONDS, path='/')
        return response

    google_enabled = register_google_routes(app, store, issue_session, digest, client_address)
    register_member_management(app, store)

    @app.before_request
    def require_admin():
        protected = request.path.startswith(('/api/', '/snapshots/', '/training_data/')) or request.path == '/video_feed'
        if not protected:
            return None
        if request.path == '/api/scd40':
            token = os.environ.get('SMARTOFFICE_DEVICE_TOKEN')
            if token and not hmac.compare_digest(request.headers.get('X-Device-Token', '').encode(), token.encode()):
                return failure('Token perangkat tidak valid.', 401)
            return None
        if request.path in PUBLIC_PATHS:
            return None
        admin_session = store.session(request.cookies.get(COOKIE_NAME))
        if not admin_session:
            return failure('Sesi berakhir. Silakan masuk kembali.', 401)
        g.admin_session = admin_session
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            if not hmac.compare_digest(request.headers.get('X-CSRF-Token', '').encode(), admin_session['csrf_token'].encode()):
                return failure('Verifikasi sesi gagal. Muat ulang halaman dan coba lagi.', 403)
        user = admin_session['user']
        if user['role'] != 'admin' and request.path != '/api/auth/logout':
            if user['status'] != 'active' or request.method not in ('GET', 'HEAD') or request.path not in MEMBER_READ_PATHS:
                return failure('Akun ini belum memiliki akses ke halaman atau data tersebut.', 403)

    @app.after_request
    def auth_headers(response):
        if request.path.startswith(('/api/', '/snapshots/', '/training_data/')) or request.path == '/video_feed':
            response.headers['Cache-Control'] = 'no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/api/auth/session')
    def admin_session_status():
        current = store.session(request.cookies.get(COOKIE_NAME))
        if not current:
            return jsonify(authenticated=False, configured=store.configured())
        return jsonify(authenticated=True, configured=store.configured(), user=current['user'], csrf_token=current['csrf_token'])

    @app.get('/api/auth/providers')
    def auth_providers():
        return jsonify(google=google_enabled)

    @app.post('/api/auth/register')
    def member_register():
        if not trusted_form():
            return failure('Buka halaman pendaftaran aplikasi dan coba lagi.', 403)
        try:
            name, email, password = member_fields(request.get_json(silent=True), require_password=True)
        except ValueError as error:
            return failure(str(error), 400)
        with store.connect() as db:
            if not allow_attempt(db, 'register', client_address(), 10):
                return rate_limited()
        password_hash = generate_password_hash(password)
        with store.connect() as db:
            create_member(db, name, email, password_hash=password_hash)
        return jsonify(message='Pendaftaran diterima. Masuk untuk melihat status.'), 202

    @app.post('/api/auth/login')
    def admin_login():
        if not trusted_form():
            return failure('Permintaan masuk tidak berasal dari aplikasi.', 403)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('username'), str) or not isinstance(data.get('password'), str):
            return failure('Isi email atau nama pengguna dan kata sandi.', 400)
        identifier = data['username'].strip()
        email = normalize_email(identifier)
        if len(identifier) > (254 if email else 40) or len(data['password']) > 128:
            return failure('Nama pengguna atau kata sandi tidak sesuai.', 400)
        if not email and not store.configured():
            return failure('Akun admin belum dibuat. Jalankan python backend/manage_admin.py pada komputer server.', 503)
        address = client_address()
        now = time.time()
        with store.connect() as db:
            db.execute('DELETE FROM login_attempts WHERE attempted_at<?', (now - 900,))
            attempts = db.execute('SELECT COUNT(*) FROM login_attempts WHERE address=?', (address,)).fetchone()[0]
            if attempts >= 10:
                return rate_limited()
            account = (find_member(db, 'email', email, lock=True) if email
                       else db.execute('SELECT * FROM admins WHERE username=?', (identifier,)).fetchone())
            password_hash = account['password_hash'] if account else None
            valid = check_password_hash(password_hash or dummy_hash, data['password'])
            if not password_hash or not valid:
                db.execute('INSERT INTO login_attempts VALUES (?,?)', (address, now))
                return failure('Nama pengguna atau kata sandi tidak sesuai. Periksa email atau nama pengguna Anda.', 401)
            if email and member_blocked(db, account['id']):
                return failure('Akun ini diblokir. Hubungi administrator VisiAir.', 403)
            user = public_member(account) if email else {'username': account['username'], 'role': 'admin'}
            table, identity = ('member_sessions', account['id']) if email else ('admin_sessions', account['username'])
            response = issue_session(db, table, identity, jsonify(authenticated=True, user=user))
            db.execute('DELETE FROM login_attempts WHERE address=?', (address,))
        return response

    @app.post('/api/auth/registrations/<member_id>/decision')
    def registration_decision(member_id):
        data = request.get_json(silent=True)
        status = data.get('status') if isinstance(data, dict) else None
        if status not in ('active', 'rejected'):
            return failure('Pilih setujui atau tolak.', 400)
        with store.connect() as db:
            begin_member_write(db)
            account = find_member(db, 'id', member_id, lock=True)
            if not account or account['status'] != 'pending' or member_blocked(db, member_id):
                return failure('Pendaftaran sudah diproses atau tidak tersedia. Muat ulang daftar.', 409)
            updated = db.execute('''UPDATE member_accounts SET status=?, decided_by=?, decided_at=?
                WHERE id=? AND status='pending' RETURNING id''',
                (status, g.admin_session['user']['username'], time.time(), member_id)).fetchone()
            if updated:
                record_member_action(db, 'approve' if status == 'active' else 'reject', member_id, account['name'])
        if not updated:
            return failure('Pendaftaran sudah diproses atau tidak ditemukan. Muat ulang daftar.', 409)
        return jsonify(status=status)

    @app.post('/api/auth/logout')
    def admin_logout():
        table = g.admin_session['table']
        with store.connect() as db:
            db.execute(f'DELETE FROM {table} WHERE token_hash=?', (g.admin_session['token_hash'],))
        response = jsonify(message='Anda telah keluar dari sesi.')
        response.delete_cookie(COOKIE_NAME, path='/', httponly=True,
                               secure=app.config['ADMIN_COOKIE_SECURE'], samesite='Lax')
        return response

    return store
