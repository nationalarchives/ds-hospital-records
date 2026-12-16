from unittest.mock import patch

import requests
import requests_mock
from django.core.cache import cache
from django.template import engines
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from app.hospitaldetails.models import Hospital
from app.lib.constants import WAGTAIL_NOTIFICATIONS_CACHE_KEY
from app.lib.context_processors import wagtail_notifications
from app.lib.wagtail_api import get_wagtail_api_notifications


@override_settings(
    WAGTAIL_API_URL="https://wagtail.example/api",
    WAGTAIL_API_KEY="test-key",
    WAGTAIL_API_CACHE_TIMEOUT=60,
)
class WagtailNotificationsTestCase(SimpleTestCase):
    def setUp(self):
        cache.delete(WAGTAIL_NOTIFICATIONS_CACHE_KEY)
        self.addCleanup(cache.delete, WAGTAIL_NOTIFICATIONS_CACHE_KEY)

    def test_fetches_and_caches_notifications(self):
        data = {"global_alert": {"title": "Alert"}}
        with requests_mock.Mocker() as mock:
            endpoint = mock.get(
                "https://wagtail.example/api/globals/notifications",
                json=data,
            )

            self.assertEqual(get_wagtail_api_notifications(), data)
            self.assertEqual(get_wagtail_api_notifications(), data)
            self.assertEqual(endpoint.call_count, 1)
            self.assertEqual(
                endpoint.last_request.headers["Authorization"], "Token test-key"
            )

    def test_empty_response_is_cached(self):
        with requests_mock.Mocker() as mock:
            endpoint = mock.get(
                "https://wagtail.example/api/globals/notifications", json={}
            )
            self.assertEqual(get_wagtail_api_notifications(), {})
            self.assertEqual(get_wagtail_api_notifications(), {})
            self.assertEqual(endpoint.call_count, 1)

    def test_api_errors_are_logged_and_do_not_break_rendering(self):
        url = "https://wagtail.example/api/globals/notifications"
        for response in (
            {"exc": requests.Timeout("timeout")},
            {"status_code": 500},
            {"text": "invalid JSON"},
        ):
            with self.subTest(response=response), requests_mock.Mocker() as mock:
                cache.delete(WAGTAIL_NOTIFICATIONS_CACHE_KEY)
                mock.get(url, **response)
                with self.assertLogs("app.lib.wagtail_api", level="ERROR"):
                    self.assertIsNone(get_wagtail_api_notifications())

    def test_api_failure_is_cached_briefly_and_retried(self):
        with requests_mock.Mocker() as mock:
            endpoint = mock.get(
                "https://wagtail.example/api/globals/notifications",
                [{"status_code": 500}, {"json": {"global_alert": {}}}],
            )
            with self.assertLogs("app.lib.wagtail_api", level="ERROR"):
                self.assertIsNone(get_wagtail_api_notifications())
            self.assertIsNone(get_wagtail_api_notifications())
            self.assertEqual(endpoint.call_count, 1)

            cache.touch(WAGTAIL_NOTIFICATIONS_CACHE_KEY, timeout=0)
            self.assertEqual(get_wagtail_api_notifications(), {"global_alert": {}})
            self.assertEqual(get_wagtail_api_notifications(), {"global_alert": {}})
            self.assertEqual(endpoint.call_count, 2)

    @override_settings(WAGTAIL_API_URL="")
    def test_missing_configuration_is_logged(self):
        with requests_mock.Mocker() as mock:
            with self.assertLogs("app.lib.wagtail_api", level="ERROR"):
                self.assertIsNone(get_wagtail_api_notifications())
            self.assertFalse(mock.called)

    @override_settings(WAGTAIL_API_KEY="")
    def test_api_key_is_optional(self):
        with requests_mock.Mocker() as mock:
            endpoint = mock.get(
                "https://wagtail.example/api/globals/notifications",
                json={"global_alert": None},
            )
            self.assertEqual(get_wagtail_api_notifications(), {"global_alert": None})
            self.assertNotIn("Authorization", endpoint.last_request.headers)

    def test_client_results_are_available_in_jinja_templates(self):
        template = engines["jinja2"].from_string(
            "{{ wagtail_notifications.global_alert.title }}"
        )
        with requests_mock.Mocker() as mock:
            mock.get(
                "https://wagtail.example/api/globals/notifications",
                json={"global_alert": {"title": "Alert"}},
            )
            self.assertEqual(template.render({}, RequestFactory().get("/")), "Alert")

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_notifications_are_available_in_jinja_templates(self, get_notifications):
        get_notifications.return_value = {"global_alert": {"title": "Alert"}}
        template = engines["jinja2"].from_string(
            "{{ wagtail_notifications.global_alert.title }}"
        )

        self.assertEqual(template.render({}, RequestFactory().get("/")), "Alert")
        get_notifications.assert_called_once_with()

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_reads_both_legacy_and_shared_cookies(self, get_notifications):
        request = RequestFactory().get(
            "/",
            HTTP_COOKIE=(
                "dismissed_notifications=%5B%22123%22%5D; "
                "dismissed_notifications=%5B456%5D"
            ),
        )
        self.assertEqual(
            wagtail_notifications(request)["dismissed_notifications"], ["123", "456"]
        )


class WagtailNotificationPagesTestCase(TestCase):
    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_detail_back_link_precedes_notifications_and_hospital(
        self, get_notifications
    ):
        hospital = Hospital.objects.create(name="Example Hospital")
        get_notifications.return_value = {
            "global_alert": {
                "title": "Global alert",
                "message": "<p>Message</p>",
                "alert_level": "high",
                "cascade": True,
                "uid": 123,
            },
        }

        response = self.client.get(
            reverse("hospitaldetails:hospital_detail", kwargs={"id": hospital.id}),
            {"q": "general", "page": "2"},
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertEqual(content.count("Back to search results"), 1)
        self.assertIn("?q=general&amp;page=2", content)
        self.assertLess(
            content.index("Back to search results"), content.index("Global alert")
        )
        self.assertIn("tna-notification-banner--high", content)
        self.assertIn('value="123"', content)
        self.assertLess(
            content.index("Global alert"), content.index(">Example Hospital</h1>")
        )

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_notification_levels(self, get_notifications):
        alert = {
            "title": "Global alert",
            "message": "<p>Message</p>",
            "cascade": True,
            "uid": 123,
        }
        get_notifications.return_value = {"global_alert": alert}

        for level in ("low", "medium", "high"):
            with self.subTest(level=level):
                alert["alert_level"] = level
                response = self.client.get(reverse("main:index"))
                self.assertContains(response, f"tna-notification-banner--{level}")
                self.assertContains(response, 'value="123"')

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_processor_runs_for_main_and_search_pages(self, get_notifications):
        get_notifications.return_value = {"global_alert": {"title": "Alert"}}

        for route in (
            "main:index",
            "main:cookies",
            "hospitaldetails:home_page",
            "hospitaldetails:search",
        ):
            with self.subTest(route=route):
                get_notifications.reset_mock()
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
                get_notifications.assert_called_once_with()

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_banners_render_rich_text_on_multiple_pages(self, get_notifications):
        get_notifications.return_value = {
            "global_alert": {
                "title": "Global alert",
                "message": '<p data-block-key="abc">Important <b>news</b> <a href="https://example.com/">information</a></p><ul><li>Update</li></ul>',
                "alert_level": "high",
                "cascade": True,
                "uid": "alert-1",
            },
        }

        for route in (
            "main:index",
            "main:cookies",
            "hospitaldetails:home_page",
            "hospitaldetails:search",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertContains(response, "Global alert")
                self.assertContains(response, "<strong>news</strong>", html=True)
                self.assertContains(response, '<ul class="tna-ul">')
                self.assertContains(response, 'href="https://example.com/"')
                self.assertContains(response, 'rel="noreferrer nofollow noopener"')
                self.assertNotContains(response, "data-block-key")
                self.assertContains(response, "tna-notification-banner--high")
                self.assertContains(response, 'data-module="tna-notification-banner"')
                self.assertContains(response, 'aria-labelledby="global-alert-heading"')
                self.assertContains(response, "tna-notification-banner__dismiss")
                self.assertContains(response, 'value="alert-1"')

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_dismissed_or_non_cascading_alert_is_not_rendered(self, get_notifications):
        alert = {
            "title": "Global alert",
            "message": "<p>Message</p>",
            "alert_level": "low",
            "cascade": True,
            "uid": "alert-1",
        }
        get_notifications.return_value = {"global_alert": alert}
        self.client.cookies["dismissed_notifications"] = "%5B%22alert-1%22%5D"
        response = self.client.get(reverse("main:index"))
        self.assertNotContains(response, "Global alert")

        alert["uid"] = 12345
        for cookie in ("%5B12345%5D", "%5B%2212345%22%5D"):
            with self.subTest(cookie=cookie):
                self.client.cookies["dismissed_notifications"] = cookie
                response = self.client.get(reverse("main:index"))
                self.assertNotContains(response, "Global alert")

        del self.client.cookies["dismissed_notifications"]
        alert["cascade"] = False
        response = self.client.get(reverse("main:index"))
        self.assertNotContains(response, "Global alert")

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_mourning_notice_is_not_rendered(self, get_notifications):
        get_notifications.return_value = {
            "mourning_notice": {"title": "Mourning notice", "message": "<p>Notice</p>"}
        }
        response = self.client.get(reverse("main:index"))
        self.assertNotContains(response, "Mourning notice")
        self.assertNotContains(response, "etna-global-alert-wrapper")

    @patch("app.lib.context_processors.get_wagtail_api_notifications")
    def test_missing_notifications_and_invalid_cookie_do_not_break_pages(
        self, get_notifications
    ):
        get_notifications.return_value = None
        self.client.cookies["dismissed_notifications"] = "%7Bbad-json"
        with self.assertLogs("app.lib.context_processors", level="WARNING"):
            response = self.client.get(reverse("main:index"))
        self.assertEqual(response.status_code, 200)
