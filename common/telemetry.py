"""OpenTelemetry set-up, spans and the custom metric catalogue (section 7.3 and 7.5).

* With APPLICATIONINSIGHTS_CONNECTION_STRING and azure-monitor-opentelemetry
  installed, traces, metrics and logs go to Application Insights; the service
  name becomes the cloud role name.
* With OTEL_EXPORTER_OTLP_ENDPOINT, spans go to an OTLP collector.
* Otherwise a local tracer provider still creates real W3C trace ids so that
  logs, events and outbound calls are correlated.

Every metric is also kept in a small in-process registry that backs the
/metrics endpoint used by the local dashboards, the Operations Agent and tests.
"""
from __future__ import annotations

import bisect
import os
import threading
import time
from collections import defaultdict
from contextlib import contextmanager

from opentelemetry import metrics as otel_metrics
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from .config import env
from .logging import log_event

_STATE = {"configured": False, "service": "unknown", "exporter": "none"}

# Allowed dimension values per metric are kept low-cardinality; patient ids,
# names and free text are never accepted as dimensions.
METRIC_CATALOGUE = {
    "sh.appointments.booked": ("counter", ("channel", "department")),
    "sh.appointments.noshow": ("counter", ("department",)),
    "sh.opd.wait_ms": ("histogram", ("department",)),
    "sh.lab.turnaround_ms": ("histogram", ("test_group",)),
    "sh.lab.critical_alerts": ("counter", ("status",)),
    "sh.prescriptions.issued": ("counter", ()),
    "sh.pharmacy.stock_low": ("counter", ("category",)),
    "sh.beds.occupancy_ratio": ("gauge", ("ward",)),
    "sh.invoices.generated": ("counter", ("type",)),
    "sh.events.published": ("counter", ("event_type", "service")),
    "sh.events.consumed": ("counter", ("event_type", "service")),
    "sh.events.dead_lettered": ("counter", ("event_type", "service")),
    "sh.events.latency_ms": ("histogram", ("event_type",)),
    "sh.agent.runs": ("counter", ("agent", "status")),
    "sh.agent.duration_ms": ("histogram", ("agent",)),
    "sh.agent.guardrail_blocks": ("counter", ("agent", "rule")),
    "sh.agent.approvals": ("counter", ("agent", "outcome")),
    "sh.agent.approval_wait_ms": ("histogram", ("agent",)),
    "sh.llm.tokens": ("counter", ("deployment", "kind", "agent")),
    "sh.llm.errors": ("counter", ("code",)),
    "sh.auth.failures": ("counter", ("reason", "service")),
    # RED metrics recorded by the HTTP middleware.
    "sh.http.requests": ("counter", ("service", "route", "status_class")),
    "sh.http.duration_ms": ("histogram", ("service", "route")),
    "sh.rag.retrievals": ("counter", ("index", "result")),
    "sh.circuit_breaker.open": ("counter", ("target",)),
}


class MetricRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.counters: dict = defaultdict(float)
        self.gauges: dict = {}
        self.histograms: dict = defaultdict(list)

    @staticmethod
    def _key(name: str, dims: dict) -> tuple:
        return (name, tuple(sorted((k, str(v)) for k, v in (dims or {}).items())))

    def add(self, name, value, dims):
        with self._lock:
            self.counters[self._key(name, dims)] += value

    def set(self, name, value, dims):
        with self._lock:
            self.gauges[self._key(name, dims)] = value

    def record(self, name, value, dims):
        with self._lock:
            series = self.histograms[self._key(name, dims)]
            bisect.insort(series, value)
            if len(series) > 2000:
                del series[::2]

    def reset(self):
        with self._lock:
            self.counters.clear(), self.gauges.clear(), self.histograms.clear()

    def snapshot(self) -> dict:
        def pct(values, p):
            if not values:
                return 0
            return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]

        with self._lock:
            out: dict = {"counters": [], "gauges": [], "histograms": []}
            for (name, dims), value in self.counters.items():
                out["counters"].append({"name": name, "dims": dict(dims), "value": value})
            for (name, dims), value in self.gauges.items():
                out["gauges"].append({"name": name, "dims": dict(dims), "value": value})
            for (name, dims), values in self.histograms.items():
                out["histograms"].append({
                    "name": name, "dims": dict(dims), "count": len(values),
                    "sum": round(sum(values), 2), "p50": pct(values, 50), "p95": pct(values, 95),
                })
            return out

    def counter_total(self, name: str, **match) -> float:
        with self._lock:
            return sum(v for (n, dims), v in self.counters.items()
                       if n == name and all(dict(dims).get(k) == str(val) for k, val in match.items()))


METRICS = MetricRegistry()
_otel_instruments: dict = {}
_gauge_values: dict = {}


def _instrument(name: str):
    if name in _otel_instruments:
        return _otel_instruments[name]
    meter = otel_metrics.get_meter("smarthospital")
    kind = METRIC_CATALOGUE.get(name, ("counter", ()))[0]
    if kind == "counter":
        inst = meter.create_counter(name)
    elif kind == "histogram":
        inst = meter.create_histogram(name, unit="ms")
    else:
        def callback(_options, metric=name):
            return [otel_metrics.Observation(v, dict(d)) for (n, d), v in _gauge_values.items() if n == metric]
        inst = meter.create_observable_gauge(name, callbacks=[callback])
    _otel_instruments[name] = inst
    return inst


def _dims(name: str, dims: dict) -> dict:
    allowed = METRIC_CATALOGUE.get(name, (None, tuple(dims)))[1]
    return {k: str(v) for k, v in dims.items() if k in allowed and v is not None}


def inc(name: str, value: float = 1, **dims) -> None:
    dims = _dims(name, dims)
    METRICS.add(name, value, dims)
    try:
        _instrument(name).add(value, dims)
    except Exception:  # never let telemetry break business logic
        pass


def observe(name: str, value: float, **dims) -> None:
    dims = _dims(name, dims)
    METRICS.record(name, float(value), dims)
    try:
        _instrument(name).record(float(value), dims)
    except Exception:
        pass


def set_gauge(name: str, value: float, **dims) -> None:
    dims = _dims(name, dims)
    METRICS.set(name, float(value), dims)
    _gauge_values[(name, tuple(sorted(dims.items())))] = float(value)
    _instrument(name)


def setup_telemetry(service_name: str) -> None:
    """Configure exporters once per process. Safe to call repeatedly."""
    _STATE["service"] = service_name
    if _STATE["configured"]:
        return
    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    conn = env("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if conn:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            configure_azure_monitor(connection_string=conn, logger_name="smarthospital")
            _STATE.update(configured=True, exporter="azure-monitor")
            return
        except ImportError:
            log_event("telemetry.azure_monitor_missing", level="WARNING", error_code="CONFIG_ERROR")
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    endpoint = env("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
            # Metrics -> collector -> Prometheus exporter (scraped by Prometheus, shown in Grafana).
            from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
            from opentelemetry.sdk.metrics import MeterProvider
            from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

            reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=endpoint, insecure=True),
                                                   export_interval_millis=15000)
            otel_metrics.set_meter_provider(MeterProvider(
                resource=Resource.create({"service.name": service_name}), metric_readers=[reader]))
            _STATE["exporter"] = "otlp"
        except ImportError:
            log_event("telemetry.otlp_missing", level="WARNING", error_code="CONFIG_ERROR")
    trace.set_tracer_provider(provider)
    _STATE["configured"] = True


def service_name() -> str:
    from .context import service_var

    return service_var.get() or _STATE["service"]


def tracer():
    return trace.get_tracer("smarthospital")


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def current_traceparent() -> str | None:
    carrier: dict = {}
    propagate.inject(carrier)
    return carrier.get("traceparent")


def inject_headers(headers: dict) -> dict:
    propagate.inject(headers)
    return headers


def extract_context(carrier: dict):
    return propagate.extract(carrier)


_SAFE_ATTR_TYPES = (str, bool, int, float)


@contextmanager
def span(name: str, kind: SpanKind = SpanKind.INTERNAL, context=None, **attributes):
    """Start a span; attributes are scrubbed and must not contain personal data."""
    from .privacy import scrub

    attrs = {k: v for k, v in scrub(attributes).items() if isinstance(v, _SAFE_ATTR_TYPES)}
    with tracer().start_as_current_span(name, kind=kind, context=context, attributes=attrs) as s:
        started = time.perf_counter()
        try:
            yield s
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            s.set_attribute("error.code", str(code))
            s.set_status(Status(StatusCode.ERROR, str(code)))
            raise
        finally:
            s.set_attribute("duration_ms", round((time.perf_counter() - started) * 1000, 2))
