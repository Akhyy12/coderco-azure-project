"""Observability with OpenTelemetry.

When APPLICATIONINSIGHTS_CONNECTION_STRING is set (in Azure), the app sends:
  - traces of every request and database query (what took how long?)
  - logs
  - custom metrics, e.g. how many applications are created and how many demos are started
to Application Insights. Locally and in tests nothing happens.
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
            log.info("Application Insights is not configured, no telemetry is sent")
            return
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor
            from opentelemetry import metrics

            configure_azure_monitor()
            self._meter = metrics.get_meter("sparet")
            self.enabled = True
            log.info("OpenTelemetry is sending to Application Insights")
        except Exception:  # noqa: BLE001 - telemetry must never stop the app
            log.exception("Could not start OpenTelemetry")

    def count(self, name, attributes=None, description=""):
        """Increments a metric, e.g. count('applications_created')."""
        if name not in self._counters:
            self._counters[name] = (
                self._meter.create_counter(f"sparet.{name}", description=description)
                if self._meter else _NoOpCounter()
            )
        try:
            self._counters[name].add(1, attributes or {})
        except Exception:  # noqa: BLE001
            log.exception("Could not send the metric %s", name)


telemetry = Telemetry()
