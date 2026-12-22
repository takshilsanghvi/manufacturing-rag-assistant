"""Compute a rough operational overview from existing local SQLite activity.

No external logging service, prompts, credentials, or duplicate message store is
introduced. JSON telemetry lives alongside each turn's existing configuration.
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path


def number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def latency_stats(values):
    ordered = sorted(values)
    return {"samples": len(values), "average_ms": round(sum(values) / len(values), 2) if values else None,
            "p95_ms": ordered[max(0, math.ceil(.95 * len(values)) - 1)] if values else None}


def saved_evaluations(directory: Path):
    results = []
    for name, filename in [("Routing smoke checks", "routing_results.json"),
                           ("Source hit@4 checks", "retrieval_results.json"),
                           ("Answer smoke checks", "answer_results.json")]:
        path = directory / filename
        try:
            rows = json.loads(path.read_text())
            if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
                raise ValueError("Invalid evaluation format")
            passed = sum((row.get("isolated") is True and row.get("source_recalled") is True)
                         if filename == "retrieval_results.json" else row.get("passed") is True for row in rows)
            results.append({"name": name, "state": "saved", "passed": passed, "total": len(rows),
                            "saved_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()})
        except (OSError, ValueError, TypeError):
            results.append({"name": name, "state": "unavailable", "passed": None, "total": None, "saved_at": None})
    return results


def overview(database, *, days: int, machine_id: str | None, evaluation_dir: Path):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat() if days else ""
    with database.transaction() as connection:
        rows = [dict(row) for row in connection.execute(
            "SELECT t.id, t.created_at, t.status, t.configuration_json, c.machine_id, c.user_id, u.username "
            "FROM turns t JOIN conversations c ON c.id=t.conversation_id JOIN users u ON u.id=c.user_id "
            "WHERE t.created_at >= ? AND (? IS NULL OR c.machine_id=?) ORDER BY t.id DESC",
            (cutoff, machine_id, machine_id))]
    outcomes, machines, fallbacks, categories, errors = (Counter() for _ in range(5))
    latency = {key: [] for key in ("total_ms", "routing_ms", "retrieval_ms", "generation_ms")}
    usage = {stage: {key: 0 for key in ("api_calls", "reported_calls", "input_tokens", "output_tokens", "total_tokens")}
             for stage in ("router", "embedding", "generation")}
    routed = observed = usage_observed = 0
    traces = []
    for row in rows:
        outcomes[row["status"]] += 1
        machines[row["machine_id"]] += 1
        configuration = json.loads(row["configuration_json"])
        routing = configuration.get("routing", {})
        if routing:
            routed += 1
            categories.update(set(routing.get("document_types", [])))
            if routing.get("fallback_reason"):
                fallbacks[routing["fallback_reason"]] += 1
        obs = configuration.get("observability")
        total = None
        reported_tokens = None
        timings = {}
        error = None
        if isinstance(obs, dict) and row["status"] != "pending":
            observed += 1
            total = obs.get("total_ms")
            if not number(total):
                total = None
            else:
                latency["total_ms"].append(total)
            timings = {key: value for key, value in obs.get("timings_ms", {}).items() if key in latency and number(value)}
            for key, value in timings.items():
                latency[key].append(value)
            error = obs.get("error_kind")
            if error:
                errors[error] += 1
            values = obs.get("usage", {})
            if any(isinstance(value, dict) for value in values.values()):
                usage_observed += 1
                reported_tokens = 0
            for stage in usage:
                value = values.get(stage)
                if not isinstance(value, dict):
                    continue
                for key in usage[stage]:
                    if number(value.get(key)):
                        usage[stage][key] += value[key]
                if number(value.get("total_tokens")):
                    reported_tokens += value["total_tokens"]
        if len(traces) < 20:
            traces.append({"id": row["id"], "created_at": row["created_at"], "username": row["username"],
                           "machine_id": row["machine_id"], "status": row["status"], "total_ms": total,
                           "error_kind": error, "document_types": routing.get("document_types", []),
                           "fallback_reason": routing.get("fallback_reason"), "timings_ms": timings,
                           "reported_tokens": reported_tokens})
    return {"days": days, "machine_id": machine_id, "total_requests": len(rows),
            "completed_requests": len(rows) - outcomes["pending"], "pending_requests": outcomes["pending"],
            "active_users": len({row["user_id"] for row in rows}), "outcomes": dict(outcomes),
            "per_machine": dict(machines), "routing_observed": routed,
            "fallback_requests": sum(fallbacks.values()), "fallback_reasons": dict(fallbacks),
            "categories": dict(categories), "error_kinds": dict(errors), "telemetry_requests": observed,
            "latency": {key: latency_stats(values) for key, values in latency.items()}, "usage": usage,
            "usage_observed_requests": usage_observed, "recent_traces": traces,
            "evaluations": saved_evaluations(evaluation_dir)}
