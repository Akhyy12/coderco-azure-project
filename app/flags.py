"""Feature flags via Unleash.

If Unleash is not configured (e.g. in tests), every flag is OFF.
If Unleash does not respond, the last known value is used (the SDK caches),
and on errors the flag counts as OFF: the app must never crash because of a flag.
"""
import logging
import os

log = logging.getLogger(__name__)

# Every flag the app knows about. Create them with the same names in Unleash.
KNOWN_FLAGS = [
    "show-statistics",     # charts and key figures on the overview
    "follow-up-reminder",  # marks applications that have waited long for a reply
    "csv-export",          # button to download everything as CSV
    "maintenance-mode",    # kill switch: stops all changes
]


class Flags:
    def __init__(self):
        self.client = None
        self.overrides = {}  # used by the tests

    def init_app(self, app):
        url = os.environ.get("UNLEASH_URL")
        if not url:
            log.warning("UNLEASH_URL is missing – all feature flags are OFF")
            return
        from UnleashClient import UnleashClient

        token = os.environ["UNLEASH_API_TOKEN"]
        try:
            # Newer SDK versions take the token as api_key
            self.client = UnleashClient(url=url, app_name="sparet", api_key=token)
        except TypeError:
            # Older versions want it as an Authorization header
            self.client = UnleashClient(
                url=url, app_name="sparet", custom_headers={"Authorization": token}
            )
        self.client.initialize_client()

    def on(self, name):
        if name in self.overrides:
            return self.overrides[name]
        if self.client is None:
            return False
        try:
            return self.client.is_enabled(name)
        except Exception:  # noqa: BLE001 - a flag must never take the app down
            log.exception("Could not read the flag %s", name)
            return False

    def snapshot(self):
        """All flags at once, passed into the templates."""
        return {name: self.on(name) for name in KNOWN_FLAGS}


flags = Flags()
