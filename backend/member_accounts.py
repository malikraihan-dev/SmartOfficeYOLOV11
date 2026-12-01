"""Self-service accounts share the installation's database and approval queue."""

import re
import secrets
import sqlite3
import time

from flask import g, jsonify, request
from werkzeug.security import generate_password_hash
from database import psycopg2

EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
CONFLICT_ERRORS = (sqlite3.IntegrityError, psycopg2.errors.UniqueViolation) if psycopg2 else (sqlite3.IntegrityError,)

SCHEMA = """
CREATE TABLE IF NOT EXISTS member_accounts (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    password_hash TEXT, google_subject TEXT UNIQUE, email_verified INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('pending', 'active', 'rejected')),
    created_at REAL NOT NULL, decided_at REAL, decided_by TEXT
);
CREATE TABLE IF NOT EXISTS member_sessions (
    token_hash TEXT PRIMARY KEY, member_id TEXT NOT NULL REFERENCES member_accounts(id),
    csrf_token TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_member_sessions_member ON member_sessions(member_id);
CREATE TABLE IF NOT EXISTS member_blocks (
    member_id TEXT PRIMARY KEY REFERENCES member_accounts(id),
    blocked_at REAL NOT NULL, blocked_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS member_audit (
    id TEXT PRIMARY KEY, occurred_at REAL NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, member_id TEXT NOT NULL, member_name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_member_audit_time ON member_audit(occurred_at);
CREATE TABLE IF NOT EXISTS oauth_transactions (
    state_hash TEXT PRIMARY KEY, browser_hash TEXT NOT NULL,
    nonce TEXT NOT NULL, verifier TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_rate_limits (
    action TEXT NOT NULL, address TEXT NOT NULL, window_id INTEGER NOT NULL,
    attempts INTEGER NOT NULL, PRIMARY KEY (action, address, window_id)
);
"""


def normalize_email(value):
    normalized = value.strip().lower() if isinstance(value, str) else ''
    return normalized if len(normalized) <= 254 and EMAIL_PATTERN.fullmatch(normalized) else None


def public_member(account):
    return {
        'username': account['name'], 'email': account['email'],
        'role': 'user', 'status': account['status'],
    }


def member_blocked(db, member_id):
    return db.execute('SELECT 1 FROM member_blocks WHERE member_id=?', (member_id,)).fetchone() is not None


def find_member(db, field, value, *, lock=False):
    if field not in ('id', 'email', 'google_subject'):
        raise ValueError('Invalid account lookup')
    suffix = ' FOR UPDATE' if lock and db.is_postgres else ''
    return db.execute(f'SELECT * FROM member_accounts WHERE {field}=?{suffix}', (value,)).fetchone()


def begin_member_write(db):
    if not db.is_postgres:
        db.execute('BEGIN IMMEDIATE')


def allow_attempt(db, action, address, limit):
    window = int(time.time()) // 900
    db.execute('DELETE FROM auth_rate_limits WHERE window_id<?', (window - 1,))
    result = db.execute('''INSERT INTO auth_rate_limits VALUES (?,?,?,1)
        ON CONFLICT(action, address, window_id) DO UPDATE SET attempts=auth_rate_limits.attempts+1
        WHERE auth_rate_limits.attempts<? RETURNING attempts''', (action, address, window, limit))
    return result.fetchone() is not None


def create_member(db, name, email, *, password_hash=None, google_subject=None, email_verified=False, approved_by=None):
    now = time.time()
    return db.execute('''INSERT INTO member_accounts
        (id, name, email, password_hash, google_subject, email_verified, status, created_at, decided_at, decided_by)
        VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING RETURNING id''',
        (secrets.token_hex(16), name, email, password_hash, google_subject, int(email_verified),
         'active' if approved_by else 'pending', now, now if approved_by else None, approved_by)).fetchone()


def member_fields(data, *, require_password):
    if not isinstance(data, dict):
        raise ValueError('Isi nama, email, dan kata sandi.')
    name, email = data.get('name'), normalize_email(data.get('email'))
    password = data.get('password', '')
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 80 or not email:
        raise ValueError('Isi nama 2–80 karakter dan alamat email yang valid.')
    if not isinstance(password, str) or ((password or require_password) and not 12 <= len(password) <= 128):
        raise ValueError('Gunakan kata sandi sepanjang 12–128 karakter.')
    return name.strip(), email, password


def record_member_action(db, action, member_id, name):
    db.execute('INSERT INTO member_audit VALUES (?,?,?,?,?,?)',
               (secrets.token_hex(16), time.time(), g.admin_session['user']['username'], action, member_id, name))


def register_member_management(app, store):
    @app.get('/api/auth/users/audit')
    def member_audit():
        with store.connect() as db:
            rows = db.execute('SELECT * FROM member_audit ORDER BY occurred_at DESC, id DESC LIMIT 100').fetchall()
        return jsonify(rows=[dict(row) for row in rows])

    @app.get('/api/auth/users')
    @app.get('/api/auth/registrations')
    def list_members():
        with store.connect() as db:
            rows = db.execute('''SELECT m.id, m.name, m.email, m.email_verified, m.created_at, m.decided_at,
                m.decided_by, b.blocked_at, b.blocked_by,
                CASE WHEN b.member_id IS NULL THEN m.status ELSE 'blocked' END AS status,
                CASE WHEN m.google_subject IS NULL THEN 'password' ELSE 'google' END AS provider
                FROM member_accounts m LEFT JOIN member_blocks b ON b.member_id=m.id
                ORDER BY CASE WHEN m.status='pending' AND b.member_id IS NULL THEN 0 ELSE 1 END, m.created_at DESC''').fetchall()
        return jsonify(rows=[dict(row) for row in rows])

    @app.post('/api/auth/users')
    def add_member():
        try:
            name, email, password = member_fields(request.get_json(silent=True), require_password=True)
        except ValueError as error:
            return jsonify(message=str(error)), 400
        password_hash = generate_password_hash(password)
        with store.connect() as db:
            created = create_member(db, name, email, password_hash=password_hash,
                                    approved_by=g.admin_session['user']['username'])
            if created:
                record_member_action(db, 'create', created['id'], name)
        if not created:
            return jsonify(message='Email sudah digunakan oleh akun lain.'), 409
        return jsonify(id=created['id']), 201

    @app.patch('/api/auth/users/<member_id>')
    def edit_member(member_id):
        try:
            name, email, password = member_fields(request.get_json(silent=True), require_password=False)
        except ValueError as error:
            return jsonify(message=str(error)), 400
        password_hash = generate_password_hash(password) if password else None
        with store.connect() as db:
            begin_member_write(db)
            account = find_member(db, 'id', member_id, lock=True)
            if not account:
                return jsonify(message='Akun tidak ditemukan. Muat ulang daftar.'), 404
            email_changed = account['email'] != email
            if account['google_subject'] and (email_changed or password):
                return jsonify(message='Akun Google hanya dapat diubah namanya.'), 400
            try:
                db.execute('''UPDATE member_accounts SET name=?, email=?, password_hash=COALESCE(?, password_hash),
                    email_verified=? WHERE id=?''', (name, email, password_hash,
                    0 if email_changed else account['email_verified'], member_id))
            except CONFLICT_ERRORS:
                db.rollback()
                return jsonify(message='Email sudah digunakan oleh akun lain.'), 409
            if email_changed or password:
                db.execute('DELETE FROM member_sessions WHERE member_id=?', (member_id,))
            record_member_action(db, 'edit', member_id, name)
        return jsonify(id=member_id)

    @app.post('/api/auth/users/<member_id>/block')
    def change_member_block(member_id):
        data = request.get_json(silent=True)
        blocked = data.get('blocked') if isinstance(data, dict) else None
        if not isinstance(blocked, bool):
            return jsonify(message='Pilih blokir atau buka blokir.'), 400
        with store.connect() as db:
            begin_member_write(db)
            account = find_member(db, 'id', member_id, lock=True)
            if not account:
                return jsonify(message='Akun tidak ditemukan. Muat ulang daftar.'), 404
            changed = member_blocked(db, member_id) != blocked
            if blocked:
                db.execute('INSERT INTO member_blocks VALUES (?,?,?) ON CONFLICT DO NOTHING',
                           (member_id, time.time(), g.admin_session['user']['username']))
                db.execute('DELETE FROM member_sessions WHERE member_id=?', (member_id,))
            else:
                db.execute('DELETE FROM member_blocks WHERE member_id=?', (member_id,))
            if changed:
                record_member_action(db, 'block' if blocked else 'unblock', member_id, account['name'])
        return jsonify(blocked=blocked)

    @app.delete('/api/auth/users/<member_id>')
    def delete_member(member_id):
        with store.connect() as db:
            begin_member_write(db)
            account = find_member(db, 'id', member_id, lock=True)
            if not account:
                return jsonify(message='Akun tidak ditemukan. Muat ulang daftar.'), 404
            db.execute('DELETE FROM member_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM member_blocks WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM member_accounts WHERE id=?', (member_id,))
            record_member_action(db, 'delete', member_id, account['name'])
        return jsonify(id=member_id)
