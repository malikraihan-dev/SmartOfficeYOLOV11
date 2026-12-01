from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from flask import Flask

from admin_auth import AdminStore, register_admin_auth


class GoogleAuthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = AdminStore(Path(temp.name) / 'auth.db')
        app = Flask(__name__)
        with patch.dict('os.environ', {
            'SMARTOFFICE_PUBLIC_URL': 'http://localhost:3000',
            'SMARTOFFICE_GOOGLE_CLIENT_ID': 'test-client',
            'SMARTOFFICE_GOOGLE_CLIENT_SECRET': 'test-secret',
        }):
            register_admin_auth(app, self.store)
        self.browser = app.test_client()
        self.other_browser = app.test_client()

    def start(self):
        response = self.browser.get('/api/auth/google/start')
        self.assertEqual(urlsplit(response.location).hostname, 'accounts.google.com')
        query = parse_qs(urlsplit(response.location).query)
        self.assertEqual(query['code_challenge_method'], ['S256'])
        return query['state'][0], query['nonce'][0]

    def test_oauth_transaction_is_browser_bound_consumed_once_and_creates_pending_member(self):
        self.assertTrue(self.browser.get('/api/auth/providers').json['google'])
        state, nonce = self.start()
        url = f'/api/auth/google/callback?state={state}&code=test-code'
        profile = {'nonce': nonce, 'sub': 'test-subject', 'email': 'tester@gmail.com',
                   'email_verified': True, 'name': 'Test Member'}
        with patch('google_auth.exchange_code', return_value=profile) as exchange:
            self.assertEqual(self.other_browser.get(url).location, '/login?reason=google')
            self.assertEqual(self.browser.get(url).location, '/account')
            self.assertEqual(self.browser.get(url).location, '/login?reason=google')
            exchange.assert_called_once()
        self.assertEqual(self.browser.get('/api/auth/session').json['user'], {
            'username': 'Test Member', 'email': 'tester@gmail.com', 'role': 'user', 'status': 'pending',
        })

    def test_oauth_rejects_bad_nonce_and_does_not_link_by_matching_email(self):
        self.browser.post('/api/auth/register', headers={'X-SmartOffice-Client': 'web'}, json={
            'name': 'Local Member', 'email': 'tester@gmail.com', 'password': 'test-long-password',
        })
        for valid_nonce, reason in ((False, 'google'), (True, 'google-conflict')):
            state, nonce = self.start()
            profile = {'nonce': nonce if valid_nonce else 'bad-nonce', 'sub': 'new-id',
                       'email': 'tester@gmail.com', 'email_verified': True}
            with patch('google_auth.exchange_code', return_value=profile):
                self.assertEqual(self.browser.get(f'/api/auth/google/callback?state={state}&code=test-code').location,
                                 f'/login?reason={reason}')
        self.assertFalse(self.browser.get('/api/auth/session').json['authenticated'])
