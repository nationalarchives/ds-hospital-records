import logging

from django.conf import settings
from django.core.cache import cache
from requests import RequestException
from tna_utilities.api import ApiError
from tna_utilities.wagtail.notifications import TNAWagtailNotifications

from app.lib.constants import WAGTAIL_NOTIFICATIONS_CACHE_KEY

logger = logging.getLogger(__name__)


def get_wagtail_api_notifications() -> dict | None:
    """
    Fetch notifications from the Wagtail API.
    """
    data = cache.get(WAGTAIL_NOTIFICATIONS_CACHE_KEY)

    if data is not None:
        return data

    try:
        data = TNAWagtailNotifications(
            settings.WAGTAIL_API_URL, settings.WAGTAIL_API_KEY
        ).get_all()
    except (ApiError, RequestException, ValueError) as exc:
        logger.error("Failed to fetch Wagtail API notifications: %s", exc)
        return None

    cache.set(
        WAGTAIL_NOTIFICATIONS_CACHE_KEY,
        data,
        timeout=settings.WAGTAIL_API_CACHE_TIMEOUT,
    )
    return data
