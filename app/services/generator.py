from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from typing import Callable, TypeVar

from pydantic import ValidationError

from app.schemas import EndpointDefinition, EntityDefinition, GenerationMeta, PlanResult
from app.settings import Settings
from app.settings import settings as default_settings

SYSTEM_PROMPT = (
    "You are a product engineering planner. Return strict JSON with keys: "
    "summary, product_type, personas, scope_now, scope_later, entities, endpoints, "
    "success_metrics, risks, release_plan."
)

STOPWORDS = {
    "a",
    "an",
    "and",
    "across",
    "app",
    "application",
    "build",
    "for",
    "from",
    "in",
    "into",
    "of",
    "or",
    "platform",
    "product",
    "service",
    "system",
    "the",
    "to",
    "tool",
    "with",
    "workspace",
}

CATEGORY_KEYWORDS: dict[str, set[str]] = {
    "internal-ops": {
        "admin",
        "approval",
        "backoffice",
        "blocker",
        "crm",
        "escalation",
        "incident",
        "internal",
        "ops",
        "operations",
        "queue",
        "review",
        "support",
        "triage",
        "workflow",
    },
    "marketplace": {
        "buyer",
        "catalog",
        "delivery",
        "fulfillment",
        "listing",
        "market",
        "marketplace",
        "match",
        "request",
        "seller",
        "supplier",
        "supply",
        "vendor",
    },
    "analytics": {
        "analytics",
        "cohort",
        "dashboard",
        "forecast",
        "insight",
        "kpi",
        "metric",
        "metrics",
        "pipeline",
        "report",
        "reporting",
        "snapshot",
        "trend",
        "trends",
    },
    "scheduling": {
        "appointment",
        "availability",
        "booking",
        "calendar",
        "reservation",
        "schedule",
        "shift",
        "slot",
    },
    "workflow-saas": {
        "board",
        "comment",
        "handoff",
        "project",
        "task",
        "team",
        "timeline",
        "workspace",
    },
}

SIGNAL_KEYWORD_WEIGHTS: dict[str, dict[str, float]] = {
    "triage": {
        "triage": 3.0,
        "blocker": 3.0,
        "incident": 2.5,
        "ticket": 2.0,
        "case": 1.5,
        "escalation": 1.5,
        "support": 0.5,
        "launch": 0.5,
    },
    "approval": {
        "approval": 2.5,
        "approve": 2.5,
        "review": 1.5,
        "audit": 2.0,
        "compliance": 2.0,
        "policy": 1.5,
    },
    "marketplace": {
        "marketplace": 3.0,
        "supplier": 2.5,
        "vendor": 2.5,
        "seller": 2.0,
        "buyer": 2.0,
        "catalog": 1.5,
        "match": 1.5,
        "market": 1.0,
    },
    "analytics": {
        "analytics": 3.0,
        "dashboard": 2.5,
        "report": 2.5,
        "reporting": 2.5,
        "kpi": 2.5,
        "metric": 2.0,
        "metrics": 2.0,
        "trend": 2.0,
        "trends": 2.0,
        "forecast": 2.0,
        "insight": 1.5,
        "weekly": 1.0,
    },
    "scheduling": {
        "schedule": 2.5,
        "calendar": 2.5,
        "booking": 2.5,
        "availability": 2.0,
        "appointment": 2.0,
        "shift": 1.5,
        "slot": 1.5,
    },
    "collaboration": {
        "workspace": 1.5,
        "task": 2.0,
        "project": 1.5,
        "handoff": 2.0,
        "comment": 1.5,
        "team": 1.0,
        "board": 2.0,
    },
}

PRODUCT_TYPE_FROM_SIGNAL = {
    "triage": "internal-ops",
    "approval": "internal-ops",
    "marketplace": "marketplace",
    "analytics": "analytics",
    "scheduling": "scheduling",
    "collaboration": "workflow-saas",
}

CORE_SCOPE_BY_PRODUCT_TYPE = {
    "internal-ops": [
        "Basic instrumentation on queue health, handoff delays and manual rework",
        "Shared activity timeline so the latest decision and next step stay visible",
    ],
    "marketplace": [
        "Basic instrumentation on request-to-match conversion and stale introductions",
        "Operator view for unmatched demand and supplier readiness gaps",
    ],
    "analytics": [
        "Timestamped reporting snapshots with visible refresh state and metric owner",
        "Simple filtering by team, workflow stage or time range for recurring reviews",
    ],
    "scheduling": [
        "Basic instrumentation on booking completion, conflicts and no-show patterns",
        "Exception queue for stale requests, conflicts or unconfirmed bookings",
    ],
    "workflow-saas": [
        "Basic instrumentation on activation, blocked work and handoff delays",
        "Activity timeline for what changed, by whom and why",
    ],
}



@dataclass(frozen=True, slots=True)
class SignalBlueprint:
    name: str
    keywords: set[str]
    personas: list[str]
    scope_now: list[str]
    scope_later: list[str]
    entities: list[EntityDefinition]
    endpoints: list[EndpointDefinition]
    metrics: list[str]
    risks: list[str]


@dataclass(frozen=True, slots=True)
class SignalMatch:
    blueprint: SignalBlueprint
    score: float


SIGNALS: tuple[SignalBlueprint, ...] = (
    SignalBlueprint(
        name="triage",
        keywords={"triage", "blocker", "incident", "support", "case", "ticket", "launch"},
        personas=[
            "Operations or support lead triaging incoming issues",
            "Cross-functional owner who needs clear status and escalation paths",
        ],
        scope_now=[
            "Structured blocker intake with severity, owner and source",
            "Review queue with explicit status transitions and next action",
            "Decision notes and audit trail on every triage outcome",
        ],
        scope_later=[
            "Automated routing based on severity or owning function",
            "Slack or email escalation notifications tied to workflow rules",
        ],
        entities=[
            EntityDefinition(name="Blocker", fields=["title", "severity", "status", "owner", "source"]),
            EntityDefinition(name="Decision", fields=["blocker_id", "outcome", "notes", "created_at"]),
        ],
        endpoints=[
            EndpointDefinition(method="POST", path="/api/blockers", description="Create a blocker record from structured intake"),
            EndpointDefinition(method="PATCH", path="/api/blockers/{id}", description="Update status, owner or escalation state"),
            EndpointDefinition(method="POST", path="/api/decisions", description="Record triage outcomes and review notes"),
        ],
        metrics=[
            "Median time from intake to first triage decision",
            "Share of blockers resolved without manual follow-up outside the workflow",
        ],
        risks=[
            "Triage states that are too vague for support and engineering handoff",
            "No visibility into who owns the next action on high-severity blockers",
        ],
    ),
    SignalBlueprint(
        name="approval",
        keywords={"approval", "approve", "review", "audit", "compliance", "policy"},
        personas=[
            "Reviewer who needs explicit approve, reject or request-changes outcomes",
            "Manager or compliance owner who needs auditability, not just status text",
        ],
        scope_now=[
            "Review workflow with explicit approve, reject and request-changes decisions",
            "Evidence capture for why a request passed or failed review",
        ],
        scope_later=[
            "Role-aware queues and delegated approvals",
        ],
        entities=[
            EntityDefinition(name="ReviewRequest", fields=["title", "status", "submitted_by", "submitted_at"]),
            EntityDefinition(name="ReviewDecision", fields=["request_id", "decision", "reviewer", "notes"]),
        ],
        endpoints=[
            EndpointDefinition(method="GET", path="/api/review-requests", description="List pending or completed review requests"),
            EndpointDefinition(method="POST", path="/api/review-decisions", description="Submit a structured review decision"),
        ],
        metrics=[
            "Time from submission to final review decision",
        ],
        risks=[
            "Capturing approval status without storing the rationale behind it",
        ],
    ),
    SignalBlueprint(
        name="marketplace",
        keywords={"market", "marketplace", "buyer", "seller", "vendor", "supplier", "catalog", "match"},
        personas=[
            "Supply-side operator curating vendors or listings",
            "Buyer-side user submitting a request and waiting for a credible match",
        ],
        scope_now=[
            "Curated supply onboarding with category and readiness status",
            "Buyer request capture with enough detail for manual review",
            "Match review workflow with owner and acceptance state",
        ],
        scope_later=[
            "Self-serve supplier analytics and ranking",
            "Payments or fulfillment only after match quality is proven",
        ],
        entities=[
            EntityDefinition(name="Supplier", fields=["name", "category", "status", "readiness_score"]),
            EntityDefinition(name="BuyerRequest", fields=["buyer_name", "need", "budget", "status"]),
            EntityDefinition(name="Match", fields=["request_id", "supplier_id", "owner", "status"]),
        ],
        endpoints=[
            EndpointDefinition(method="POST", path="/api/buyer-requests", description="Capture a buyer-side need for review"),
            EndpointDefinition(method="GET", path="/api/suppliers", description="List suppliers available for matching"),
            EndpointDefinition(method="POST", path="/api/matches", description="Create or update a supplier match decision"),
        ],
        metrics=[
            "Share of buyer requests that receive at least one viable match",
            "Time from request intake to accepted supplier introduction",
        ],
        risks=[
            "Building payments before supplier quality and manual review are reliable",
            "Weak request intake leading to poor matches and operator rework",
        ],
    ),
    SignalBlueprint(
        name="analytics",
        keywords={"analytics", "dashboard", "metric", "report", "forecast", "kpi", "insight"},
        personas=[
            "Operator who needs trusted metrics without spreadsheet cleanup",
            "Manager who needs trends and exceptions, not just raw counts",
        ],
        scope_now=[
            "Source-of-truth metric definitions for the core operational questions",
            "Trend or exception views for the main workflow bottlenecks",
            "Exportable reporting snapshot for weekly review",
        ],
        scope_later=[
            "Segment comparisons and cohort analysis",
            "Forecasting once the event model is stable",
        ],
        entities=[
            EntityDefinition(name="MetricDefinition", fields=["name", "owner", "formula", "refresh_window"]),
            EntityDefinition(name="MetricSnapshot", fields=["metric_name", "value", "captured_at", "segment"]),
        ],
        endpoints=[
            EndpointDefinition(method="GET", path="/api/metrics", description="Read the current metric snapshot"),
            EndpointDefinition(method="GET", path="/api/reports/weekly", description="Generate a weekly reporting snapshot"),
        ],
        metrics=[
            "Time from event capture to visible reporting update",
            "Number of review decisions still made outside the reporting workflow",
        ],
        risks=[
            "Dashboards that are not tied to operational decisions",
            "Starting with too many KPIs before the event model is trustworthy",
        ],
    ),
    SignalBlueprint(
        name="scheduling",
        keywords={"schedule", "calendar", "booking", "appointment", "availability", "shift", "slot"},
        personas=[
            "Coordinator matching availability against demand",
            "Participant who needs fast confirmation and clear next steps",
        ],
        scope_now=[
            "Availability capture with conflict-aware scheduling rules",
            "Booking flow with confirmation and reschedule states",
            "Operator view for exceptions, conflicts and no-shows",
        ],
        scope_later=[
            "Calendar sync and reminder automation",
            "Capacity forecasting after booking behavior stabilizes",
        ],
        entities=[
            EntityDefinition(name="AvailabilityWindow", fields=["owner", "starts_at", "ends_at", "status"]),
            EntityDefinition(name="Booking", fields=["requester", "slot_id", "status", "confirmed_at"]),
        ],
        endpoints=[
            EndpointDefinition(method="GET", path="/api/availability", description="List open time windows"),
            EndpointDefinition(method="POST", path="/api/bookings", description="Create or update a booking"),
        ],
        metrics=[
            "Share of requests booked without manual coordination",
            "Reschedule rate for confirmed bookings",
        ],
        risks=[
            "Confirmation logic that ignores conflicts or no-show handling",
        ],
    ),
    SignalBlueprint(
        name="collaboration",
        keywords={"workspace", "task", "project", "handoff", "comment", "team", "board"},
        personas=[
            "Individual contributor working through assigned tasks",
            "Team lead who needs visibility into blocked work and handoffs",
        ],
        scope_now=[
            "Shared work board with status, owner and due context",
            "Comment or handoff notes directly attached to the work item",
            "Recent activity feed for what changed and why",
        ],
        scope_later=[
            "Role-based permissions across teams or workspaces",
            "Automated handoff suggestions from repeated workflow patterns",
        ],
        entities=[
            EntityDefinition(name="Task", fields=["title", "status", "owner", "priority"]),
            EntityDefinition(name="Comment", fields=["task_id", "author", "body", "created_at"]),
        ],
        endpoints=[
            EndpointDefinition(method="GET", path="/api/tasks", description="List work items for the current board"),
            EndpointDefinition(method="PATCH", path="/api/tasks/{id}", description="Update status, owner or priority"),
            EndpointDefinition(method="POST", path="/api/comments", description="Add handoff notes or contextual updates"),
        ],
        metrics=[
            "Cycle time for the core work item from open to done",
            "Rate of tasks blocked because context was lost in handoff",
        ],
        risks=[
            "Generic task tracking with no support for actual handoff context",
        ],
    ),
)


class ProviderPlanError(RuntimeError):
    pass



def _normalize_words(idea: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", idea.lower())



def _extract_focus_terms(words: list[str]) -> list[str]:
    counts = Counter(word for word in words if len(word) > 2 and word not in STOPWORDS)
    return [word for word, _count in counts.most_common(4)]



def _score_signal(signal: SignalBlueprint, unique_words: set[str]) -> float:
    weights = SIGNAL_KEYWORD_WEIGHTS[signal.name]
    score = sum(weights.get(word, 1.0) for word in unique_words if word in signal.keywords or word in weights)

    if signal.name == "analytics" and {"dashboard", "report", "reporting", "kpi", "metric", "metrics"} & unique_words:
        if {"trend", "trends", "weekly", "snapshot"} & unique_words:
            score += 1.0
    if signal.name == "triage" and {"blocker", "incident", "ticket", "case"} & unique_words:
        score += 1.0
    if signal.name == "marketplace" and {"buyer", "supplier", "vendor", "seller"} & unique_words:
        score += 0.5

    return score


def _score_signal_matches(words: list[str]) -> list[SignalMatch]:
    unique_words = set(words)
    matches: list[SignalMatch] = []
    for signal in SIGNALS:
        score = _score_signal(signal, unique_words)
        if score >= 1.0:
            matches.append(SignalMatch(blueprint=signal, score=score))

    matches.sort(key=lambda item: item.score, reverse=True)
    return matches


def _detect_product_type(words: list[str], signal_matches: list[SignalMatch]) -> str:
    unique_words = set(words)
    category_scores = {
        category: sum(1.0 for word in unique_words if word in keywords)
        for category, keywords in CATEGORY_KEYWORDS.items()
    }

    if signal_matches:
        dominant_match = signal_matches[0]
        category_scores[PRODUCT_TYPE_FROM_SIGNAL[dominant_match.blueprint.name]] += dominant_match.score
        if len(signal_matches) > 1:
            secondary_match = signal_matches[1]
            category_scores[PRODUCT_TYPE_FROM_SIGNAL[secondary_match.blueprint.name]] += secondary_match.score * 0.35

    best_category, best_score = max(category_scores.items(), key=lambda item: item[1])
    return best_category if best_score > 0 else "workflow-saas"


def _select_signal_matches(signal_matches: list[SignalMatch], product_type: str, words: list[str]) -> list[SignalMatch]:
    if not signal_matches:
        return []

    dominant = signal_matches[0]
    selected = [dominant]
    unique_words = set(words)
    explicit_triage_words = {"triage", "blocker", "ticket", "case"}

    for candidate in signal_matches[1:]:
        if candidate.score < 2.0:
            continue
        if candidate.blueprint.name == "analytics" and candidate.score >= 4.0 and dominant.blueprint.name in {"marketplace", "scheduling"}:
            selected.append(candidate)
            if len(selected) == 3:
                break
            continue
        if candidate.score < dominant.score * 0.55 and dominant.score - candidate.score > 1.5:
            continue
        if product_type == "analytics" and dominant.blueprint.name == "analytics" and candidate.blueprint.name == "triage":
            if not (explicit_triage_words & unique_words and candidate.score >= 4.5):
                continue
        if product_type in {"marketplace", "scheduling"} and candidate.blueprint.name == "triage" and dominant.blueprint.name != "triage":
            continue

        selected.append(candidate)
        if len(selected) == 3:
            break

    return selected


def _matched_blueprints(signal_matches: list[SignalMatch]) -> list[SignalBlueprint]:
    return [item.blueprint for item in signal_matches]



def _dedupe_strings(items: list[str], limit: int) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for item in items:
        normalized = item.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)
        if len(unique) == limit:
            break
    return unique



T = TypeVar("T")


def _dedupe_models(items: list[T], key_fn: Callable[[T], str], limit: int) -> list[T]:
    unique: list[T] = []
    seen: set[str] = set()
    for item in items:
        key = key_fn(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
        if len(unique) == limit:
            break
    return unique



def _default_personas(product_type: str) -> list[str]:
    defaults = {
        "internal-ops": [
            "Operator running the workflow day to day",
            "Manager reviewing exceptions, throughput and ownership",
        ],
        "marketplace": [
            "Marketplace operator balancing demand, supply and quality",
            "User trying to complete the request without extra coordination",
        ],
        "analytics": [
            "Analyst or operator maintaining a trusted reporting layer",
            "Decision-maker using metrics to prioritize the next fix",
        ],
        "scheduling": [
            "Coordinator responsible for matching slots to demand",
            "Participant expecting a clear confirmation and follow-up",
        ],
        "workflow-saas": [
            "Primary user executing the central workflow repeatedly",
            "Lead who needs visibility into blocked work and outcomes",
        ],
    }
    return defaults[product_type]



def _build_summary(idea: str, product_type: str, focus_terms: list[str], matched_signals: list[SignalBlueprint]) -> str:
    signal_names = [signal.name for signal in matched_signals]
    focus_text = ", ".join(focus_terms[:3]) if focus_terms else "core workflow"
    if product_type == "analytics":
        emphasis = "Keep the first release anchored in trusted definitions, refresh visibility and review-ready reporting."
    elif product_type == "marketplace":
        emphasis = "Validate request quality and match operations before payments or ranking."
    elif product_type == "scheduling":
        emphasis = "Prove availability handling and confirmation logic before integrations."
    elif "triage" in signal_names or product_type == "internal-ops":
        emphasis = "Prioritize fast intake, explicit decision states and ownership handoff before automation."
    else:
        emphasis = "Start with the workflow that proves value in one session and instrument the bottlenecks."

    return f"First-release plan for {idea}. Product type: {product_type}. Focus areas inferred from the brief: {focus_text}. {emphasis}"



def _fallback_plan(idea: str) -> PlanResult:
    words = _normalize_words(idea)
    signal_matches = _score_signal_matches(words)
    product_type = _detect_product_type(words, signal_matches)
    selected_matches = _select_signal_matches(signal_matches, product_type, words)
    matched_signals = _matched_blueprints(selected_matches)
    focus_terms = _extract_focus_terms(words)

    personas = [persona for signal in matched_signals for persona in signal.personas]
    personas.extend(_default_personas(product_type))

    scope_now = [item for signal in matched_signals for item in signal.scope_now]
    scope_now.extend(CORE_SCOPE_BY_PRODUCT_TYPE[product_type])

    scope_later = [item for signal in matched_signals for item in signal.scope_later]
    if product_type == "marketplace":
        scope_later.append("Supplier scoring informed by historical match outcomes")
    elif product_type == "analytics":
        scope_later.append("Anomaly alerts only after the metric model is stable")
    else:
        scope_later.append("Integrations only after the main workflow and data model stop changing weekly")

    entities = [entity for signal in matched_signals for entity in signal.entities]
    endpoints = [endpoint for signal in matched_signals for endpoint in signal.endpoints]
    metrics = [metric for signal in matched_signals for metric in signal.metrics]
    risks = [risk for signal in matched_signals for risk in signal.risks]

    if not matched_signals:
        entities.extend(
            [
                EntityDefinition(name="User", fields=["email", "name", "created_at"]),
                EntityDefinition(name="Workspace", fields=["name", "owner", "status", "created_at"]),
                EntityDefinition(name="Activity", fields=["workspace_id", "type", "created_at", "actor"]),
            ]
        )
        endpoints.extend(
            [
                EndpointDefinition(method="POST", path="/api/workspaces", description="Create the core workspace or object for the workflow"),
                EndpointDefinition(method="POST", path="/api/actions", description="Execute the primary value action"),
                EndpointDefinition(method="GET", path="/api/activities", description="Review recent activity and outcomes"),
            ]
        )
        metrics.extend(
            [
                "Time to first successful outcome in the core workflow",
                "Completion rate of the primary workflow",
            ]
        )
        risks.extend(
            [
                "Trying to support too many personas before the main workflow is credible",
                "No instrumentation on where users abandon the first-release flow",
            ]
        )

    metrics.extend(
        [
            "Activation rate for the first meaningful outcome",
            "Share of records that still require off-platform coordination",
        ]
    )
    risks.extend(
        [
            "Shipping generic CRUD screens without supporting the actual decision flow",
            "Expanding scope before the saved workflow data is reliable enough for reporting",
        ]
    )

    release_plan = [
        "Phase 1: model the core workflow with a small but reviewable data shape and clear state transitions",
        "Phase 2: tighten validation, operator feedback loops and reporting on the primary bottlenecks",
        "Phase 3: add integrations or automation only after manual review states and metrics are trustworthy",
    ]

    plan_payload = {
        "summary": _build_summary(idea, product_type, focus_terms, matched_signals),
        "product_type": product_type,
        "personas": _dedupe_strings(personas, limit=4),
        "scope_now": _dedupe_strings(scope_now, limit=5),
        "scope_later": _dedupe_strings(scope_later, limit=3),
        "entities": _dedupe_models(entities, key_fn=lambda item: item.name, limit=4),
        "endpoints": _dedupe_models(endpoints, key_fn=lambda item: f"{item.method}:{item.path}", limit=4),
        "success_metrics": _dedupe_strings(metrics, limit=4),
        "risks": _dedupe_strings(risks, limit=4),
        "release_plan": release_plan,
    }
    return PlanResult.model_validate(plan_payload)



def _provider_plan(idea: str, settings: Settings) -> PlanResult:
    base_url = settings.openai_base_url.rstrip("/")
    url = f"{base_url}/chat/completions"
    payload = {
        "model": settings.openai_model,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Idea: {idea}"},
        ],
        "temperature": 0.3,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.openai_api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.provider_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return PlanResult.model_validate(parsed)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise ProviderPlanError("Provider request failed; generated a deterministic fallback plan instead.") from exc
    except (KeyError, json.JSONDecodeError) as exc:
        raise ProviderPlanError("Provider response was not valid JSON; generated a deterministic fallback plan instead.") from exc
    except ValidationError as exc:
        raise ProviderPlanError("Provider response did not match the plan schema; generated a deterministic fallback plan instead.") from exc



def generate_plan(idea: str, settings: Settings | None = None) -> tuple[GenerationMeta, PlanResult]:
    active_settings = settings or default_settings
    clean_idea = idea.strip()
    if active_settings.provider_enabled:
        try:
            return (
                GenerationMeta(engine="provider", provider_attempted=True),
                _provider_plan(clean_idea, active_settings),
            )
        except ProviderPlanError as exc:
            return (
                GenerationMeta(
                    engine="deterministic",
                    provider_attempted=True,
                    fallback_reason="provider_error",
                    fallback_message=str(exc),
                ),
                _fallback_plan(clean_idea),
            )

    return GenerationMeta(engine="deterministic"), _fallback_plan(clean_idea)
