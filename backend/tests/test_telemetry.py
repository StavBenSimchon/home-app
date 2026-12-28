import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

from app.telemetry import HomeAppConfigurator, SanitizingBatchSpanProcessor

BACKEND_ROOT = Path(__file__).resolve().parents[1]
INSTRUMENT = shutil.which("opentelemetry-instrument")


def _base_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "OTEL_PYTHON_DISTRO": "home_app",
            "OTEL_PYTHON_CONFIGURATOR": "home_app",
            "OTEL_SERVICE_NAME": "home-app-backend-test",
            "OTEL_TRACES_EXPORTER": "none",
            "OTEL_METRICS_EXPORTER": "none",
            "OTEL_LOGS_EXPORTER": "none",
            "OTEL_TRACES_SAMPLER": "parentbased_always_on",
            "OTEL_RESOURCE_ATTRIBUTES": "service.version=1.2.3,host.id=private-host,user.id=private-user",
        }
    )
    env.pop("OTEL_CONFIG_FILE", None)
    env.pop("OTEL_SDK_DISABLED", None)
    return env


def _run_instrumented(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    assert INSTRUMENT is not None, "opentelemetry-instrument must be installed in the test image"
    return subprocess.run(
        [INSTRUMENT, sys.executable, *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_auto_instrumentation_startup_propagation_sampling_and_hygiene() -> None:
    result = _run_instrumented(["tests/telemetry_startup_check.py"], _base_env())

    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert "telemetry startup, propagation, sampling, and sanitization checks passed" in result.stdout


def test_sdk_opt_out_disables_configuration_and_instrumentors() -> None:
    env = _base_env()
    env.update(
        {
            "OTEL_SDK_DISABLED": "true",
            "OTEL_TRACES_EXPORTER": "otlp",
            "OTEL_METRICS_EXPORTER": "otlp",
            "OTEL_LOGS_EXPORTER": "otlp",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:1",
        }
    )
    check = """
import os
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
assert not isinstance(trace.get_tracer_provider(), TracerProvider)
for instrumentor in (FastAPIInstrumentor(), HTTPXClientInstrumentor(), SQLAlchemyInstrumentor(), AsyncPGInstrumentor()):
    assert not vars(instrumentor).get('_is_instrumented_by_opentelemetry', False)
assert os.environ['OTEL_TRACES_EXPORTER'] == 'none'
assert os.environ['OTEL_METRICS_EXPORTER'] == 'none'
assert os.environ['OTEL_LOGS_EXPORTER'] == 'none'
"""
    result = _run_instrumented(["-c", check], env)

    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def test_configurator_installs_sanitizing_export_processor(monkeypatch) -> None:
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    monkeypatch.delenv("OTEL_CONFIG_FILE", raising=False)
    with patch("opentelemetry.sdk._configuration._initialize_components") as initialize:
        HomeAppConfigurator()._configure(auto_instrumentation_version="test")

    assert initialize.call_args.kwargs["export_span_processor"] is SanitizingBatchSpanProcessor


def test_configurator_rejects_config_file_that_could_bypass_hygiene(monkeypatch) -> None:
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    monkeypatch.setenv("OTEL_CONFIG_FILE", "unreviewed.yaml")

    try:
        HomeAppConfigurator()._configure()
    except RuntimeError as exc:
        assert "could bypass span sanitization" in str(exc)
    else:
        raise AssertionError("OTEL_CONFIG_FILE must not bypass the sanitizing exporter")


def test_production_image_wraps_uvicorn_and_defaults_to_opt_out() -> None:
    dockerfile = (BACKEND_ROOT / "Dockerfile").read_text()
    production = dockerfile.split("FROM base AS prod", 1)[1]

    assert '"opentelemetry-instrument", "uvicorn", "app.main:app"' in production
    assert "OTEL_SDK_DISABLED=true" in dockerfile
    assert "OTEL_PYTHON_DISTRO=home_app" in dockerfile
    assert "OTEL_PYTHON_CONFIGURATOR=home_app" in dockerfile
