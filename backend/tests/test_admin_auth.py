"""Authentication tests use an isolated DB, with no app.py/device imports."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from flask import Flask, jsonify
from werkzeug.security import check_password_hash
from admin_auth import AdminStore, COOKIE_NAME, register_admin_auth


class AdminAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = AdminStore(Path(self.temp.name) / 'auth.db')
        self.store.set_admin('admin', 'test-admin-password-2026')
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, ADMIN_WEB_ORIGINS=['http://127.0.0.1:3000'])
        register_admin_auth(self.app, self.store)
        for route in ['/api/status', '/api/member/status', '/api/sensors/dataset', '/api/sensors/export', '/video_feed', '/snapshots/test.jpg', '/training_data/test.jpg']:
            self.app.add_url_rule(route, route, lambda: jsonify(ok=True))
        self.app.add_url_rule('/api/data/clear', 'clear', lambda: jsonify(ok=True), methods=['POST'])
        self.app.add_url_rule('/api/scd40', 'scd40', lambda: jsonify(ok=True), methods=['POST'])
        self.client = self.app.test_client()
        self.headers = {'X-SmartOffice-Client': 'web', 'Origin': 'http://127.0.0.1:3000'}

    def login(self, password='test-admin-password-2026'):
        return self.client.post('/api/auth/login', json={'username': 'admin', 'password': password}, headers=self.headers)

    def test_anonymous_cannot_read_api_images_video_or_exports(self):
        for path in ['/api/status', '/api/sensors/export', '/video_feed', '/snapshots/test.jpg', '/training_data/test.jpg']:
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post('/api/data/clear').status_code, 401)
        self.assertFalse(self.client.get('/api/auth/session').json['authenticated'])

    def test_login_sets_private_cookie_and_stores_only_hashes(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        cookie = response.headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Lax', cookie)
        self.assertIn('Max-Age=28800', cookie)
        session = self.client.get('/api/auth/session').json
        self.assertEqual(session['user'], {'username': 'admin', 'role': 'admin'})
        self.assertTrue(session['csrf_token'])
        raw = self.client.get_cookie(COOKIE_NAME).value
        with self.store.connect() as db:
            account = db.execute('SELECT * FROM admins').fetchone()
            token = db.execute('SELECT token_hash FROM admin_sessions').fetchone()[0]
        self.assertNotEqual(token, raw)
        self.assertNotEqual(account['password_hash'], 'test-admin-password-2026')
        self.assertTrue(check_password_hash(account['password_hash'], 'test-admin-password-2026'))
        self.assertEqual(self.client.get('/api/status').headers['Cache-Control'], 'no-store')

    def test_mutations_require_csrf_and_logout_revokes_replayed_cookie(self):
        self.login()
        raw = self.client.get_cookie(COOKIE_NAME).value
        self.assertEqual(self.client.post('/api/data/clear').status_code, 403)
        csrf = self.client.get('/api/auth/session').json['csrf_token']
        headers = {'X-CSRF-Token': csrf}
        self.assertEqual(self.client.post('/api/data/clear', headers=headers).status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout', headers=headers).status_code, 200)
        self.client.set_cookie(COOKIE_NAME, raw)
        self.assertEqual(self.client.get('/api/status').status_code, 401)

    def test_expiry_and_password_reset_revoke_access(self):
        self.login()
        with self.store.connect() as db:
            db.execute('UPDATE admin_sessions SET expires_at=0')
        self.assertEqual(self.client.get('/api/status').status_code, 401)
        self.login()
        self.store.set_admin('admin', 'new-admin-password-2026')
        self.assertEqual(self.client.get('/api/status').status_code, 401)
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login('new-admin-password-2026').status_code, 200)

    def test_invalid_login_and_cross_origin_are_rejected(self):
        for data in [None, [], [1], {'username': 'admin'}, {'username': 12, 'password': 'a'}]:
            self.assertEqual(self.client.post('/api/auth/login', json=data, headers=self.headers).status_code, 400)
        self.assertEqual(self.login('wrong-password').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/login', json={'username': 'admin', 'password': 'test-admin-password-2026'}).status_code, 403)
        self.assertEqual(self.client.post('/api/auth/login', json={}, headers={**self.headers, 'Origin': 'https://other.example'}).status_code, 403)

    def test_missing_account_has_setup_message_and_credentials_are_validated(self):
        with self.store.connect() as db:
            db.execute('DELETE FROM admins')
        self.assertFalse(self.client.get('/api/auth/session').json['configured'])
        self.assertEqual(self.login().status_code, 503)
        for username, password in [('x', 'long-enough-password'), ('admin', 'short')]:
            with self.assertRaises(ValueError):
                self.store.set_admin(username, password)

    def test_login_is_rate_limited_and_secure_cookie_can_be_enabled(self):
        for _ in range(10):
            self.assertEqual(self.login('wrong-password').status_code, 401)
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers['Retry-After'], '900')
        with self.store.connect() as db:
            db.execute('DELETE FROM login_attempts')
        self.app.config['ADMIN_COOKIE_SECURE'] = True
        self.assertIn('Secure', self.login().headers['Set-Cookie'])

    def test_device_ingest_remains_separate_from_admin_session(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(self.client.post('/api/scd40').status_code, 200)
        with patch.dict('os.environ', {'SMARTOFFICE_DEVICE_TOKEN': 'device-test-only'}):
            self.assertEqual(self.client.post('/api/scd40').status_code, 401)
            self.assertEqual(self.client.post('/api/scd40', headers={'X-Device-Token': 'device-test-only'}).status_code, 200)

    def test_self_registration_requires_admin_approval_and_limits_active_member(self):
        member = self.app.test_client()
        registration = {'name': 'Member Demo', 'email': ' Member@example.com ',
                        'password': 'long-member-password', 'role': 'admin', 'status': 'active'}
        self.assertEqual(member.post('/api/auth/register', json=registration).status_code, 403)
        self.assertEqual(member.post('/api/auth/register', json=registration, headers=self.headers).status_code, 202)
        self.assertEqual(member.post('/api/auth/register', json={**registration, 'password': 'other-password'},
                                     headers=self.headers).status_code, 202)
        login = member.post('/api/auth/login', json={'username': 'MEMBER@example.com', 'password': registration['password']},
                            headers=self.headers)
        self.assertEqual(login.json['user']['role'], 'user')
        self.assertEqual(login.json['user']['status'], 'pending')
        self.assertEqual(member.get('/api/member/status').status_code, 403)
        self.assertEqual(member.get('/api/auth/registrations').status_code, 403)

        admin = self.login()
        rows = self.client.get('/api/auth/registrations').json['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['email_verified'], 0)
        path = f"/api/auth/registrations/{rows[0]['id']}/decision"
        admin_headers = {'X-CSRF-Token': admin.json['csrf_token']}
        self.assertEqual(self.client.post(path, json={'status': 'active'}).status_code, 403)
        self.assertEqual(member.post(path, json={'status': 'active'}, headers={'X-CSRF-Token': login.json['csrf_token']}).status_code, 403)
        self.assertEqual(self.client.post(path, json={'status': 'active'}, headers=admin_headers).status_code, 200)
        self.assertEqual(self.client.post(path, json={'status': 'rejected'}, headers=admin_headers).status_code, 409)
        self.assertEqual(member.get('/api/auth/session').json['user']['status'], 'active')
        self.assertEqual(member.get('/api/member/status').status_code, 200)
        self.assertEqual(member.get('/api/sensors/dataset').status_code, 200)
        for path in ['/api/status', '/api/sensors/export', '/video_feed', '/snapshots/test.jpg', '/training_data/test.jpg']:
            self.assertEqual(member.get(path).status_code, 403, path)
        self.assertEqual(member.post('/api/auth/logout', headers={'X-CSRF-Token': login.json['csrf_token']}).status_code, 200)
        self.assertEqual(member.get('/api/member/status').status_code, 401)

    def test_member_management_saves_changes_revokes_access_and_deletes_account(self):
        admin = self.login()
        headers = {'X-CSRF-Token': admin.json['csrf_token']}
        fields = {'name': 'User Awal', 'email': 'member@example.com', 'password': 'long-member-password'}
        self.assertEqual(self.client.post('/api/auth/users', json=fields).status_code, 403)
        created = self.client.post('/api/auth/users', json=fields, headers=headers)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.post('/api/auth/users', json=fields, headers=headers).status_code, 409)
        path = f"/api/auth/users/{created.json['id']}"
        member = self.app.test_client()

        def member_login(email, password):
            return member.post('/api/auth/login', json={'username': email, 'password': password}, headers=self.headers)

        existing = member_login(fields['email'], fields['password'])
        self.assertEqual(existing.json['user']['status'], 'active')
        self.assertEqual(member.delete(path, headers={'X-CSRF-Token': existing.json['csrf_token']}).status_code, 403)
        changed = {'name': 'User Baru', 'email': 'new@example.com', 'password': 'new-member-password'}
        self.assertEqual(self.client.patch(path, json=changed, headers=headers).status_code, 200)
        self.assertFalse(member.get('/api/auth/session').json['authenticated'])
        self.assertEqual(member_login(changed['email'], changed['password']).json['user']['username'], changed['name'])
        self.assertEqual(self.client.post(path + '/block', json={'blocked': True}, headers=headers).status_code, 200)
        self.assertFalse(member.get('/api/auth/session').json['authenticated'])
        self.assertEqual(member_login(changed['email'], changed['password']).status_code, 403)
        self.assertEqual(self.client.get('/api/auth/users').json['rows'][0]['status'], 'blocked')
        self.assertEqual(self.client.post(path + '/block', json={'blocked': False}, headers=headers).status_code, 200)
        self.assertEqual(member_login(changed['email'], changed['password']).json['user']['status'], 'active')
        self.assertEqual(self.client.delete(path, headers=headers).status_code, 200)
        self.assertFalse(member.get('/api/auth/session').json['authenticated'])
        self.assertEqual(self.client.get('/api/auth/users').json['rows'], [])
        audit = self.client.get('/api/auth/users/audit').json['rows']
        self.assertEqual([row['action'] for row in audit], ['delete', 'unblock', 'block', 'edit', 'create'])
        self.assertEqual(audit[0]['member_name'], changed['name'])
        self.assertEqual(audit[0]['actor'], 'admin')


if __name__ == '__main__':
    unittest.main()
