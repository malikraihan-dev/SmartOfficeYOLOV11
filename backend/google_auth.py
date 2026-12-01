"""Optional Google OpenID Connect with one-time, browser-bound transactions."""

import base64
import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

from flask import redirect, request

from member_accounts import (allow_attempt, begin_member_write, create_member, find_member,
                             member_blocked, normalize_email, public_member)

OAUTH_COOKIE = 'smartoffice_oauth'
CALLBACK = '/api/auth/google/callback'
OAUTH_SECONDS = 600


def google_settings():
    client_id = os.environ.get('SMARTOFFICE_GOOGLE_CLIENT_ID', '').strip()
    secret = os.environ.get('SMARTOFFICE_GOOGLE_CLIENT_SECRET', '').strip()
    origin = os.environ.get('SMARTOFFICE_PUBLIC_URL', '').strip().rstrip('/')
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return None
    local = parsed.hostname in ('localhost', '127.0.0.1', '::1')
    if not (client_id and secret and parsed.hostname and not parsed.username and not parsed.password
            and not (parsed.path or parsed.query or parsed.fragment)
            and (parsed.scheme == 'https' or (parsed.scheme == 'http' and local))):
        return None
    return client_id, secret, f'{origin}{CALLBACK}', parsed.scheme == 'https'


def exchange_code(settings, code, verifier):
    import requests
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    client_id, secret, callback, _ = settings
    with requests.Session() as http:
        response = http.post('https://oauth2.googleapis.com/token', data={
            'code': code, 'client_id': client_id, 'client_secret': secret, 'redirect_uri': callback,
            'grant_type': 'authorization_code', 'code_verifier': verifier,
        }, timeout=6)
        response.raise_for_status()
        transport = Request(session=http)

        def get_certificate(url, **kwargs):
            kwargs['timeout'] = 6
            return transport(url, **kwargs)

        return id_token.verify_oauth2_token(response.json()['id_token'], get_certificate, client_id)


def register_google_routes(app, store, issue_session, digest, client_address):
    settings = google_settings()

    @app.get('/api/auth/google/start')
    def google_start():
        if not settings:
            return redirect('/login?reason=google')
        client_id, _, callback, secure = settings
        state, browser, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(4))
        now = time.time()
        with store.connect() as db:
            if not allow_attempt(db, 'google', client_address(), 30):
                return redirect('/login?reason=google-limit')
            db.execute('DELETE FROM oauth_transactions WHERE expires_at<=?', (now,))
            db.execute('INSERT INTO oauth_transactions VALUES (?,?,?,?,?)',
                       (digest(state), digest(browser), nonce, verifier, now + OAUTH_SECONDS))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        response = redirect('https://accounts.google.com/o/oauth2/v2/auth?' + urlencode({
            'client_id': client_id, 'redirect_uri': callback, 'response_type': 'code',
            'scope': 'openid email profile', 'state': state, 'nonce': nonce,
            'code_challenge': challenge, 'code_challenge_method': 'S256',
        }))
        response.set_cookie(OAUTH_COOKIE, browser, max_age=OAUTH_SECONDS, path=CALLBACK,
                            httponly=True, secure=secure, samesite='Lax')
        return response

    @app.get(CALLBACK)
    def google_callback():
        if not settings:
            return redirect('/login?reason=google')

        def finish(response):
            response.delete_cookie(OAUTH_COOKIE, path=CALLBACK, httponly=True, secure=settings[3], samesite='Lax')
            response.headers['Referrer-Policy'] = 'no-referrer'
            return response

        state, browser = request.args.get('state', ''), request.cookies.get(OAUTH_COOKIE, '')
        failed = redirect('/login?reason=google')
        if not state or not browser or len(state) > 100 or len(browser) > 100:
            return finish(failed)
        with store.connect() as db:
            transaction = db.execute('''DELETE FROM oauth_transactions
                WHERE state_hash=? AND browser_hash=? AND expires_at>?
                RETURNING nonce, verifier''', (digest(state), digest(browser), time.time())).fetchone()
        code = request.args.get('code', '')
        if not transaction or not code or len(code) > 2048 or request.args.get('error'):
            return finish(failed)
        try:
            profile = exchange_code(settings, code, transaction['verifier'])
        except Exception as error:
            app.logger.warning('Google OIDC failed (%s)', type(error).__name__)
            return finish(failed)
        nonce = profile.get('nonce')
        subject = profile.get('sub')
        email = normalize_email(profile.get('email'))
        if not (isinstance(nonce, str) and hmac.compare_digest(nonce.encode(), transaction['nonce'].encode())
                and isinstance(subject, str) and 0 < len(subject) <= 255 and email and profile.get('email_verified') is True):
            return finish(failed)
        google_owns_email = email.endswith('@gmail.com') or bool(profile.get('hd'))
        name = profile.get('name') or email.split('@')[0]
        with store.connect() as db:
            begin_member_write(db)
            account = find_member(db, 'google_subject', subject, lock=True)
            if not account:
                create_member(db, str(name).strip()[:80] or email[:80], email,
                              google_subject=subject, email_verified=google_owns_email)
                account = find_member(db, 'google_subject', subject, lock=True)
            if not account:
                return finish(redirect('/login?reason=google-conflict'))
            if member_blocked(db, account['id']):
                return finish(redirect('/login?reason=blocked'))
            user = public_member(account)
            destination = '/monitoring' if user['status'] == 'active' else '/account'
            response = issue_session(db, 'member_sessions', account['id'], redirect(destination))
        return finish(response)

    return bool(settings)
