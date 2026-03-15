"""
core/openlit_client.py — OpenLIT observability integration for NexusFlow

OpenLIT is an OpenTelemetry-native LLM observability platform.
One call to init() auto-instruments every LiteLLM request, capturing:
  • Traces: model name, latency, prompt/response content, finish reason
  • Metrics: token counts, cost estimates, error rates
  • All 44+ LLM providers NexusFlow supports (via LiteLLM)

Configuration is entirely through environment variables — no code changes
needed to switch from console-mode (dev) to a real OTel backend (prod):

  Dev (default, no env vars needed):
    Traces stream to stdout — visible in the terminal running NexusFlow.

  Production (set in .env):
    OPENLIT_URL            — OTLP endpoint, e.g. http://localhost:4318
    OPENLIT_API_KEY        — OpenLIT platform API key (optional)
    OTEL_EXPORTER_OTLP_ENDPOINT — standard OTel override

Supported backends: OpenLIT Cloud, Grafana/Tempo, Jaeger, Zipkin, Datadog,
Dynatrace, New Relic, Honeycomb — anything accepting OTLP.

OpenLIT docs: https://docs.openlit.io
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger("nexusflow.openlit")


def init() -> bool:
    """
    Initialise OpenLIT instrumentation.

    Called once at server startup from app/server.py lifespan().
    Returns True if instrumentation was activated, False if openlit is not
    installed or init failed (NexusFlow continues normally either way).

    Instrumentation is AUTOMATIC — no decorators or code changes needed
    anywhere else. LiteLLM calls are captured transparently.

    Disable completely by setting OPENLIT_DISABLED=1 in your .env.
    """
    if os.environ.get("OPENLIT_DISABLED", "").strip() in ("1", "true", "yes"):
        logger.info("[OpenLIT] Disabled via OPENLIT_DISABLED env var.")
        return False

    try:
        import openlit  # noqa: F401 — presence check
    except ImportError:
        logger.debug("[OpenLIT] Package not installed — skipping instrumentation.")
        return False
    except Exception as _import_err:
        # openlit may trigger async-generator errors or other compat issues at import
        logger.debug("[OpenLIT] Import error (skipping): %s", _import_err)
        return False

    try:
        import openlit

        otlp_endpoint = os.environ.get("OPENLIT_URL") or os.environ.get(
            "OTEL_EXPORTER_OTLP_ENDPOINT"
        )
        api_key = os.environ.get("OPENLIT_API_KEY", "")
        app_name = os.environ.get("OPENLIT_APP_NAME", "NexusFlow")

        # When no endpoint is configured, OpenLIT writes traces to stdout —
        # ideal for development.  In production, set OPENLIT_URL.
        init_kwargs: dict = dict(
            application_name=app_name,
            # Disable OpenLIT's own batch telemetry to Anthropic (not relevant here)
            collect_gpu_stats=False,
        )
        if otlp_endpoint:
            init_kwargs["otlp_endpoint"] = otlp_endpoint
        if api_key:
            init_kwargs["otlp_headers"] = {"Authorization": f"Bearer {api_key}"}

        openlit.init(**init_kwargs)

        if otlp_endpoint:
            logger.info(
                "[OpenLIT] Instrumentation active → %s (app: %s)",
                otlp_endpoint,
                app_name,
            )
        else:
            logger.info(
                "[OpenLIT] Instrumentation active → console/stdout (dev mode). "
                "Set OPENLIT_URL in .env to send traces to a backend."
            )
        return True

    except Exception as exc:
        # Never crash the server due to observability setup failure.
        logger.warning("[OpenLIT] Init failed (non-fatal): %s", exc)
        return False


def get_tracer():
    """
    Return an OpenTelemetry Tracer for manual spans.

    Usage (optional — for NexusFlow-specific spans beyond LLM calls):

        from core.openlit_client import get_tracer
        tracer = get_tracer()
        with tracer.start_as_current_span("planner.analyze") as span:
            span.set_attribute("nexusflow.mode", "agent")
            result = await planner.analyze(...)

    Returns a no-op tracer if OpenTelemetry is not available.
    """
    try:
        from opentelemetry import trace
        return trace.get_tracer("nexusflow")
    except ImportError:
        # Return a null-safe object so callers don't need try/except
        return _NoopTracer()


class _NoopTracer:
    """Minimal no-op tracer used when opentelemetry is not installed."""

    def start_as_current_span(self, name: str, **_):
        from contextlib import contextmanager

        @contextmanager
        def _noop():
            yield _NoopSpan()

        return _noop()


class _NoopSpan:
    def set_attribute(self, *_): pass
    def add_event(self, *_): pass
    def set_status(self, *_): pass
