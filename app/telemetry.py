"""Observability med OpenTelemetry.

När APPLICATIONINSIGHTS_CONNECTION_STRING finns (i Azure) skickar appen:
  - spårning av varje request och databasfråga (hur lång tid tog vad?)
  - loggar
  - egna mätvärden, t.ex. hur många ansökningar som skapas och hur många demon som startas
till Application Insights. Lokalt och i tester händer ingenting.
"""
import logging
import os

log = logging.getLogger(__name__)


class _NoOpCounter:
    def add(self, amount, attributes=None):
        pass


class Telemetry:
    def __init__(self):
        self.enabled = False
        self._counters = {}
        self._meter = None

    def init(self):
        if not os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
            log.info("Application Insights är inte konfigurerat, ingen telemetri skickas")
            return
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor
            from opentelemetry import metrics

            configure_azure_monitor()
            self._meter = metrics.get_meter("sparet")
            self.enabled = True
            log.info("OpenTelemetry skickar till Application Insights")
        except Exception:  # noqa: BLE001 – telemetri får aldrig stoppa appen
            log.exception("Kunde inte starta OpenTelemetry")

    def count(self, name, attributes=None, description=""):
        """Räknar upp ett mätvärde, t.ex. count('applications_created')."""
        if name not in self._counters:
            self._counters[name] = (
                self._meter.create_counter(f"sparet.{name}", description=description)
                if self._meter else _NoOpCounter()
            )
        try:
            self._counters[name].add(1, attributes or {})
        except Exception:  # noqa: BLE001
            log.exception("Kunde inte skicka mätvärdet %s", name)


telemetry = Telemetry()
