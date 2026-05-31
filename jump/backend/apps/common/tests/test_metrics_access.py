"""Access-control tests for ``GET /api/v1/metrics``.

The metrics endpoint exposes operational counters whose enumeration leaks
traffic shape, so it must never be reachable by anonymous public clients.
Its access model (see ``apps.common.views.MetricsView``) is:

  * Loopback peer (127.0.0.1 / ::1) → always allowed, no token.
  * Any other peer → must send ``Authorization: Bearer <METRICS_SCRAPE_TOKEN>``.
  * Wrong / missing token from a non-loopback peer → 404 (not 401, so a
    scanner can't even confirm the endpoint exists).
  * ``X-Forwarded-For`` is deliberately ignored: only the immediate peer
    (``REMOTE_ADDR``) decides loopback, so a public client cannot spoof
    its way in by claiming to be 127.0.0.1.

These assertions pin the contract so a future refactor cannot quietly
re-open the endpoint to the public internet.
"""

from django.test import Client, TestCase, override_settings

_TOKEN = "test-scrape-token-do-not-use-in-prod"


@override_settings(METRICS_SCRAPE_TOKEN=_TOKEN)
class MetricsAccessControlTest(TestCase):
    def setUp(self):
        self.client = Client()

    def test_loopback_without_token_is_allowed(self):
        resp = self.client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(resp.status_code, 200)

    def test_non_loopback_without_token_is_hidden(self):
        resp = self.client.get("/api/v1/metrics", REMOTE_ADDR="203.0.113.7")
        self.assertEqual(resp.status_code, 404)

    def test_non_loopback_with_wrong_token_is_hidden(self):
        resp = self.client.get(
            "/api/v1/metrics",
            REMOTE_ADDR="203.0.113.7",
            HTTP_AUTHORIZATION="Bearer not-the-real-token",
        )
        self.assertEqual(resp.status_code, 404)

    def test_non_loopback_with_correct_token_is_allowed(self):
        resp = self.client.get(
            "/api/v1/metrics",
            REMOTE_ADDR="203.0.113.7",
            HTTP_AUTHORIZATION=f"Bearer {_TOKEN}",
        )
        self.assertEqual(resp.status_code, 200)

    def test_spoofed_forwarded_for_loopback_is_hidden(self):
        # A public peer claiming to be loopback via X-Forwarded-For must
        # NOT be trusted: only REMOTE_ADDR counts.
        resp = self.client.get(
            "/api/v1/metrics",
            REMOTE_ADDR="203.0.113.7",
            HTTP_X_FORWARDED_FOR="127.0.0.1",
        )
        self.assertEqual(resp.status_code, 404)


@override_settings(METRICS_SCRAPE_TOKEN=None)
class MetricsAccessControlNoTokenConfiguredTest(TestCase):
    """With no token configured, only loopback may scrape; any bearer
    token from a non-loopback peer is rejected (can't match an unset
    secret)."""

    def setUp(self):
        self.client = Client()

    def test_loopback_still_allowed_without_token(self):
        resp = self.client.get("/api/v1/metrics", REMOTE_ADDR="::1")
        self.assertEqual(resp.status_code, 200)

    def test_non_loopback_with_any_token_is_hidden(self):
        resp = self.client.get(
            "/api/v1/metrics",
            REMOTE_ADDR="203.0.113.7",
            HTTP_AUTHORIZATION="Bearer anything",
        )
        self.assertEqual(resp.status_code, 404)
