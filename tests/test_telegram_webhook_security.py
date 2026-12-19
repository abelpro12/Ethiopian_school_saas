from django.test import TestCase, Client, override_settings
from django.urls import reverse
import hmac


class TelegramWebhookSecurityTests(TestCase):
    """
    Regression test suite for BLK-03: Telegram Webhook Fail-Closed Security.
    Verifies:
    1. Fails closed (403 Forbidden) when TELEGRAM_BOT_SECRET_TOKEN is not configured in settings/env.
    2. Rejects request (403 Forbidden) when X-Telegram-Bot-Api-Secret-Token is missing.
    3. Rejects request (403 Forbidden) when X-Telegram-Bot-Api-Secret-Token is invalid/incorrect.
    4. Accepts request (200 OK) when valid X-Telegram-Bot-Api-Secret-Token header matches configured secret.
    """

    def setUp(self):
        self.client = Client()
        self.url = reverse('communication:telegram_webhook')

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN=None)
    def test_missing_secret_configuration_fails_closed(self):
        """
        BLK-03: When TELEGRAM_BOT_SECRET_TOKEN is unset/empty, webhook MUST fail closed (403).
        """
        response = self.client.post(
            self.url,
            data='{"message": {"text": "hello"}}',
            content_type='application/json',
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='some_random_token'
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn(b'not configured', response.content)

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN='configured_prod_secret_12345')
    def test_missing_secret_header_is_forbidden(self):
        """
        BLK-03: When secret is configured, an incoming request missing the header MUST return 403.
        """
        response = self.client.post(
            self.url,
            data='{"message": {"text": "hello"}}',
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn(b'Invalid Telegram secret token', response.content)

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN='configured_prod_secret_12345')
    def test_incorrect_secret_header_is_forbidden(self):
        """
        BLK-03: When secret header does not match, return 403.
        """
        response = self.client.post(
            self.url,
            data='{"message": {"text": "hello"}}',
            content_type='application/json',
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='wrong_attacker_token'
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn(b'Invalid Telegram secret token', response.content)

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN='configured_prod_secret_12345')
    def test_get_request_is_not_allowed(self):
        """
        Webhooks must only accept POST requests; GET requests are rejected with 405 Method Not Allowed.
        """
        response = self.client.get(
            self.url,
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='configured_prod_secret_12345'
        )
        self.assertEqual(response.status_code, 405)

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN='configured_prod_secret_12345')
    def test_malformed_json_payload_returns_400(self):
        """
        Malformed JSON or non-JSON payloads return 400 Bad Request without unhandled exceptions.
        """
        response = self.client.post(
            self.url,
            data='this-is-not-valid-json{{{',
            content_type='application/json',
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='configured_prod_secret_12345'
        )
        self.assertEqual(response.status_code, 400)

    @override_settings(TELEGRAM_BOT_SECRET_TOKEN='configured_prod_secret_12345')
    def test_valid_secret_header_is_accepted(self):
        """
        BLK-03: When secret header matches configured secret, webhook processes successfully (200 OK).
        """
        response = self.client.post(
            self.url,
            data='{"update_id": 1001, "message": {"chat": {"id": 12345}, "text": "/status"}}',
            content_type='application/json',
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='configured_prod_secret_12345'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'OK')


