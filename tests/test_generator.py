from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import PlanResult
from app.services import generator
from app.services.generator import ProviderPlanError, _provider_plan, generate_plan
from app.settings import Settings


class _FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")



def build_client(tmp_path: Path, **settings_overrides: object) -> TestClient:
    settings = Settings(db_path=tmp_path / "test.db", data_dir=tmp_path, openai_api_key="")
    for key, value in settings_overrides.items():
        setattr(settings, key, value)
    return TestClient(create_app(settings))



def test_fallback_plan_contains_required_sections_and_context() -> None:
    meta, plan = generate_plan("Internal workspace for launch blocker triage across support and product")

    assert meta.engine == "deterministic"
    assert isinstance(plan, PlanResult)
    assert plan.product_type == "internal-ops"
    assert any("blocker" in item.lower() or "triage" in item.lower() for item in plan.scope_now)
    assert any(entity.name == "Blocker" for entity in plan.entities)
    assert any(endpoint.path == "/api/blockers" for endpoint in plan.endpoints)



def test_generate_flow_persists_history_meta_and_export(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        generate_response = client.post(
            "/api/generate",
            json={"idea": "Internal workspace for triaging launch blockers across support and product"},
        )
        history_response = client.get("/api/history")
        export_response = client.get("/api/export.md")
        health_response = client.get("/api/health")

    assert generate_response.status_code == 200
    generate_payload = generate_response.json()
    assert generate_payload["meta"] == {
        "engine": "deterministic",
        "provider_attempted": False,
        "fallback_reason": None,
        "fallback_message": None,
    }

    assert history_response.status_code == 200
    history_items = history_response.json()["items"]
    assert len(history_items) == 1
    assert history_items[0]["meta"]["engine"] == "deterministic"

    assert export_response.status_code == 200
    assert "MVP planning export" in export_response.text
    assert "Scope now" in export_response.text
    assert "Provider attempted: no" in export_response.text
    assert health_response.json()["service"] == "mvp-planning-studio"



def test_generate_endpoint_rejects_blank_or_short_ideas(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        response = client.post("/api/generate", json={"idea": "too short"})

    assert response.status_code == 422



def test_history_limit_is_respected(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        for index in range(3):
            response = client.post(
                "/api/generate",
                json={"idea": f"Internal workspace idea number {index} for launch blocker triage"},
            )
            assert response.status_code == 200

        history_response = client.get("/api/history", params={"limit": 2})

    assert history_response.status_code == 200
    assert len(history_response.json()["items"]) == 2



def test_provider_failure_surfaces_fallback_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_provider_plan(_idea: str, _settings: Settings) -> PlanResult:
        raise ProviderPlanError("Provider request failed; generated a deterministic fallback plan instead.")

    monkeypatch.setattr(generator, "_provider_plan", fake_provider_plan)

    meta, plan = generate_plan(
        "Marketplace for curated supplier introductions",
        Settings(openai_api_key="test-key"),
    )

    assert meta.engine == "deterministic"
    assert meta.provider_attempted is True
    assert meta.fallback_reason == "provider_error"
    assert "deterministic fallback" in meta.fallback_message.lower()
    assert plan.product_type == "marketplace"



def test_provider_response_is_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    invalid_payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "summary": "Too short",
                            "product_type": "internal-ops",
                            "personas": ["Only one persona"],
                        }
                    )
                }
            }
        ]
    }

    monkeypatch.setattr(
        generator.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _FakeResponse(invalid_payload),
    )

    with pytest.raises(ProviderPlanError) as exc:
        _provider_plan("Internal review workflow", Settings(openai_api_key="test-key"))

    assert "did not match the plan schema" in str(exc.value)



def test_reporting_brief_prefers_analytics_without_triage_endpoints() -> None:
    _meta, plan = generate_plan("Dashboard for weekly support KPIs and incident trends")

    endpoint_paths = {endpoint.path for endpoint in plan.endpoints}

    assert plan.product_type == "analytics"
    assert "/api/metrics" in endpoint_paths
    assert "/api/reports/weekly" in endpoint_paths
    assert "/api/blockers" not in endpoint_paths
    assert all("saved history" not in item.lower() for item in plan.scope_now)



def test_marketplace_brief_keeps_marketplace_core_with_reporting_support() -> None:
    _meta, plan = generate_plan("Analytics workspace for tracking supplier match quality and weekly marketplace KPIs")

    endpoint_paths = {endpoint.path for endpoint in plan.endpoints}

    assert plan.product_type == "marketplace"
    assert "/api/buyer-requests" in endpoint_paths
    assert "/api/matches" in endpoint_paths
    assert "/api/metrics" in endpoint_paths
    assert any("supplier" in item.lower() or "match" in item.lower() for item in plan.scope_now)



def test_explicit_triage_brief_stays_internal_ops() -> None:
    _meta, plan = generate_plan("Internal workspace for blocker triage dashboard and escalation review")

    endpoint_paths = {endpoint.path for endpoint in plan.endpoints}

    assert plan.product_type == "internal-ops"
    assert "/api/blockers" in endpoint_paths
    assert any("triage" in item.lower() or "blocker" in item.lower() for item in plan.scope_now)
