"""A cold-start HTML page must fail readiness without crashing verification."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace


def test_startup_html_is_not_mistaken_for_ready_api(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "deploy/http_smoke.py"
    spec = importlib.util.spec_from_file_location("http_smoke_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    def not_json():
        raise ValueError("startup HTML")
    monkeypatch.setattr(module.requests, "get", lambda *a, **k: SimpleNamespace(
        status_code=200, text="Starting MedRAG", json=not_json))
    checks = module.check("https://demo.example")
    assert not checks["dependencies_healthy"]
    assert not checks["authentication_required"]
    assert not checks["openapi_available"]


def test_non_object_json_is_not_a_ready_api(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "deploy/http_smoke.py"
    spec = importlib.util.spec_from_file_location("http_smoke_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.requests, "get", lambda *a, **k: SimpleNamespace(
        status_code=200, text="[]", json=lambda: []))
    checks = module.check("https://demo.example")
    assert not checks["dependencies_healthy"]
    assert not checks["openapi_available"]
