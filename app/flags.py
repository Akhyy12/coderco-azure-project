"""Feature flags via Unleash.

Om Unleash inte är konfigurerat (t.ex. i tester) är alla flaggor AV.
Om Unleash inte svarar används senast kända värde (SDK:n cachar),
och vid fel räknas flaggan som AV – appen ska aldrig krascha p.g.a. en flagga.
"""
import logging
import os

log = logging.getLogger(__name__)

# Alla flaggor appen känner till. Skapa dem med samma namn i Unleash.
KNOWN_FLAGS = [
    "show-statistics",     # grafer och nyckeltal på översikten
    "follow-up-reminder",  # markerar ansökningar som väntat på svar länge
    "csv-export",          # knapp för att ladda ner allt som CSV
    "maintenance-mode",    # kill switch: stoppar alla ändringar
    "platsbanken-import",  # hämta annonser från Platsbanken
    "email-reminders",     # påminnelser via mejl (reminders.py)
    "document-uploads",    # ladda upp CV och personligt brev
]


class Flags:
    def __init__(self):
        self.client = None
        self.overrides = {}  # används av testerna

    def init_app(self, app):
        url = os.environ.get("UNLEASH_URL")
        if not url:
            log.warning("UNLEASH_URL saknas – alla feature flags är AV")
            return
        from UnleashClient import UnleashClient

        token = os.environ["UNLEASH_API_TOKEN"]
        try:
            # Nyare versioner av SDK:n tar emot token som api_key
            self.client = UnleashClient(url=url, app_name="sparet", api_key=token)
        except TypeError:
            # Äldre versioner vill ha den som en Authorization-header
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
        except Exception:  # noqa: BLE001 – en flagga får aldrig fälla appen
            log.exception("Kunde inte läsa flaggan %s", name)
            return False

    def snapshot(self):
        """Alla flaggor på en gång, skickas in i mallarna."""
        return {name: self.on(name) for name in KNOWN_FLAGS}


flags = Flags()
