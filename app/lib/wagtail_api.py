import logging

from django.conf import settings
from django.core.cache import cache
from requests import RequestException
from tna_utilities.api import ApiError
from tna_utilities.wagtail.notifications import TNAWagtailNotifications

from app.lib.constants import WAGTAIL_NOTIFICATIONS_CACHE_KEY

logger = logging.getLogger(__name__)

FAILURE_CACHE_TIMEOUT = 30


def get_wagtail_api_notifications() -> dict | None:
    """
    Fetch notifications from the Wagtail API.
    """
    missing = object()
    data = cache.get(WAGTAIL_NOTIFICATIONS_CACHE_KEY, missing)

    if data is not missing:
        return data

    try:
        data = TNAWagtailNotifications(
            settings.WAGTAIL_API_URL, settings.WAGTAIL_API_KEY
        ).get_all()
    except (ApiError, RequestException, ValueError) as exc:
        logger.error("Failed to fetch Wagtail API notifications: %s", exc)
        cache.set(WAGTAIL_NOTIFICATIONS_CACHE_KEY, None, timeout=FAILURE_CACHE_TIMEOUT)
        return None

    cache.set(
        WAGTAIL_NOTIFICATIONS_CACHE_KEY,
        data,
        timeout=settings.WAGTAIL_API_CACHE_TIMEOUT,
    )
    return data
