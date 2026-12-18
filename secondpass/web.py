"""HTTP desk. Memory stays on the server. The browser never sees the API key."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from secondpass.agent import ACTIONS, decide, recall_query, reflect_query, resolution_memory
from secondpass.cases import OPEN_CASES
from secondpass.config import Settings
from secondpass.memory import build_memory
from secondpass.store import Store

ROOT = Path(__file__).resolve().parent.parent

_FACT_KEYS = (
    "delta_pct",
    "work_order",
    "sku",
    "reship_ticket",
    "days_outstanding",
    "line_amount_cents",
    "revisions_billed",
    "revisions_covered",
)


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    store = Store(settings.db_path)
    store.seed_cases(OPEN_CASES)
    memory = build_memory(
        store,
        backend=settings.backend,
        bank_id=settings.bank_id,
        base_url=settings.base_url,
        api_key=settings.api_key,
    )
    app.config["STORE"] = store
    app.config["MEMORY"] = memory

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(memory.status())

    @app.get("/api/cases")
    def cases():
        all_cases = [_public_case(item) for item in store.list_cases()]
        open_count = sum(1 for item in all_cases if item["status"] == "open")
        return jsonify(
            {
                "cases": all_cases,
                "summary": {
                    "total": len(all_cases),
                    "open": open_count,
                    "resolved": len(all_cases) - open_count,
                },
            }
        )

    @app.post("/api/cases")
    def create_case():
        body = request.get_json(silent=True) or {}
        vendor = str(body.get("vendor") or "").strip()
        invoice_number = str(body.get("invoice_number") or "").strip()
        exception_type = str(body.get("exception_type") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if not vendor or not invoice_number or not exception_type or not reason:
            return (
                jsonify(
                    {
                        "error": (
                            "Vendor, invoice number, exception type, and reason are required."
                        )
                    }
                ),
                400,
            )

        try:
            amount_cents = _parse_optional_cents(body.get("amount_cents"))
            po_amount_cents = _parse_optional_cents(body.get("po_amount_cents"))
            facts = _extract_facts(body)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        raw_evidence = body.get("evidence")
        if isinstance(raw_evidence, str):
            evidence = [line.strip() for line in raw_evidence.splitlines() if line.strip()]
        elif isinstance(raw_evidence, list):
            evidence = [str(line).strip() for line in raw_evidence if str(line).strip()]
        else:
            evidence = []
        if not evidence:
            evidence = [reason]

        case = {
            "id": _unique_case_id(store, f"{vendor}-{invoice_number}"),
            "vendor": vendor,
            "invoice_number": invoice_number,
            "invoice_date": str(body.get("invoice_date") or "").strip()
            or datetime.now(timezone.utc).date().isoformat(),
            "amount_cents": amount_cents,
            "po_amount_cents": po_amount_cents,
            "exception_type": exception_type,
            "reason": reason,
            "queue_hint": str(body.get("queue_hint") or "").strip() or "New intake",
            "facts": facts,
            "evidence": evidence,
        }
        stored = store.add_case(case)
        return jsonify({"case": _public_case(stored)}), 201

    @app.get("/api/cases/<case_id>")
    def case_detail(case_id: str):
        case = store.get_case(case_id)
        if case is None:
            return jsonify({"error": "Unknown exception"}), 404
        return jsonify({"case": _public_case(case)})

    @app.post("/api/cases/<case_id>/review")
    def review(case_id: str):
        case = store.get_case(case_id)
        if case is None:
            return jsonify({"error": "Unknown exception"}), 404
        body = request.get_json(silent=True) or {}
        use_memory = bool(body.get("use_memory", True))
        explain = bool(body.get("explain", False))
        started = datetime.now(timezone.utc)
        query = recall_query(case)
        memories = []
        if use_memory:
            try:
                memories = memory.recall(query, vendor=case["vendor"], budget="mid")
            except Exception as exc:
                return jsonify({"error": f"Memory recall failed. {exc}"}), 502
        recommendation = decide(case, memories if use_memory else [], used_bank=use_memory)
        elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        reflection = None
        if explain and use_memory:
            try:
                reflection = memory.reflect(
                    reflect_query(case, recommendation),
                    context="SecondPass accounts payable exception desk",
                )
            except Exception as exc:
                reflection = None
                recommendation["reflect_error"] = str(exc)
        return jsonify(
            {
                "case": _public_case(case),
                "use_memory": use_memory,
                "query": query,
                "budget": "mid" if use_memory else None,
                "backend": memory.status(),
                "elapsed_ms": elapsed_ms,
                "memories": memories,
                "recommendation": recommendation,
                "reflection": reflection,
                "actions": ACTIONS,
            }
        )

    @app.post("/api/cases/<case_id>/resolve")
    def resolve(case_id: str):
        case = store.get_case(case_id)
        if case is None:
            return jsonify({"error": "Unknown exception"}), 404
        body = request.get_json(silent=True) or {}
        action = body.get("action") or "escalate"
        if action not in ACTIONS:
            return jsonify({"error": "Unknown action"}), 400
        note = (body.get("note") or "").strip()
        if not note:
            return jsonify({"error": "A note is required before the desk will retain it."}), 400
        recommended = body.get("recommended_action") or action
        content = resolution_memory(case, action, note, recommended)
        document_id = f"desk-{case_id}-{int(datetime.now(timezone.utc).timestamp())}"
        try:
            memory.retain(
                content=content,
                context="analyst confirmed resolution",
                document_id=document_id,
                metadata={
                    "vendor": case["vendor"],
                    "invoice_number": case["invoice_number"],
                    "action": action,
                    "exception_type": case["exception_type"],
                },
            )
        except Exception as exc:
            return jsonify({"error": f"Could not retain the resolution. {exc}"}), 502
        stored = store.resolve(case_id, action, note, body.get("source") or "analyst")
        return jsonify(
            {
                "case": _public_case(stored),
                "retained": {"document_id": document_id, "content": content},
            }
        )

    @app.post("/api/cases/<case_id>/similar")
    def similar(case_id: str):
        case = store.get_case(case_id)
        if case is None:
            return jsonify({"error": "Unknown exception"}), 404
        if case["status"] != "resolved":
            return jsonify({"error": "Resolve the open invoice before filing a similar one."}), 400
        body = request.get_json(silent=True) or {}
        base_facts = dict(case.get("facts") or _facts_from(case))
        try:
            override_facts = _extract_facts(body)
            amount_cents = (
                _parse_optional_cents(body["amount_cents"])
                if "amount_cents" in body
                else case.get("amount_cents")
            )
            po_amount_cents = (
                _parse_optional_cents(body["po_amount_cents"])
                if "po_amount_cents" in body
                else case.get("po_amount_cents")
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        base_facts.update(override_facts)
        invoice_number = str(body.get("invoice_number") or "").strip() or _next_invoice_number(
            store, case["invoice_number"]
        )
        reason = str(body.get("reason") or "").strip() or case["reason"]
        clone = {
            "id": _similar_id(store, case_id),
            "vendor": case["vendor"],
            "invoice_number": invoice_number,
            "invoice_date": datetime.now(timezone.utc).date().isoformat(),
            "amount_cents": amount_cents,
            "po_amount_cents": po_amount_cents,
            "exception_type": case["exception_type"],
            "reason": reason,
            "queue_hint": "Similar to a case this desk already closed",
            "facts": base_facts,
            "evidence": list(case.get("evidence") or [])
            + [f"Filed as a follow-up to {case['invoice_number']}."],
        }
        stored = store.add_case(clone)
        return jsonify({"case": _public_case(stored)})

    @app.get("/api/memories")
    def memories_list():
        query = (request.args.get("query") or "").strip()
        vendor = (request.args.get("vendor") or "").strip() or None
        if query:
            try:
                items = memory.recall(query, vendor=vendor, budget="mid")
            except Exception as exc:
                return jsonify({"error": f"Memory recall failed. {exc}"}), 502
        else:
            items = memory.list_memories()
        return jsonify({"backend": memory.status(), "memories": items})

    @app.post("/api/memories")
    def memories_retain():
        body = request.get_json(silent=True) or {}
        content = str(body.get("content") or "").strip()
        if not content:
            return jsonify({"error": "Memory content is required."}), 400
        vendor = str(body.get("vendor") or "").strip()
        exception_type = str(body.get("exception_type") or "").strip()
        action = str(body.get("action") or "").strip()
        if vendor and exception_type and action:
            if action not in ACTIONS:
                return jsonify({"error": "Unknown action"}), 400
            content = (
                f"{vendor} desk policy. exception_type={exception_type}. "
                f"Resolution: {action}. Analyst note: {content.rstrip('.')}."
            )
        context = str(body.get("context") or "").strip() or "standing ap resolution"
        memory_type = str(body.get("type") or "world").strip()
        if memory_type not in {"world", "experience"}:
            memory_type = "world"
        document_id = str(body.get("document_id") or "").strip() or (
            f"policy-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        )
        metadata = {"kind": "manual-entry"}
        if vendor:
            metadata["vendor"] = vendor
        try:
            memory.retain(
                content=content,
                context=context,
                document_id=document_id,
                metadata=metadata,
                memory_type=memory_type,
            )
        except Exception as exc:
            return jsonify({"error": f"Could not retain memory. {exc}"}), 502
        return (
            jsonify(
                {
                    "memory": {
                        "document_id": document_id,
                        "text": content,
                        "context": context,
                        "type": memory_type,
                    }
                }
            ),
            201,
        )

    @app.post("/api/reset")
    def reset():
        store.reset_queue(OPEN_CASES)
        if memory.backend == "local":
            store.clear_memories()
            memory.seed()
        return jsonify({"ok": True, "backend": memory.status()})

    return app


def _similar_id(store: Store, case_id: str) -> str:
    suffix = 2
    while store.get_case(f"{case_id}-follow-{suffix}") is not None:
        suffix += 1
    return f"{case_id}-follow-{suffix}"


def _unique_case_id(store: Store, seed: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", seed.lower()).strip("-") or "case"
    candidate = slug
    suffix = 2
    while store.get_case(candidate) is not None:
        candidate = f"{slug}-{suffix}"
        suffix += 1
    return candidate


def _next_invoice_number(store: Store, base_invoice: str) -> str:
    existing = {item["invoice_number"] for item in store.list_cases()}
    root = re.sub(r"-[B-Z]$", "", base_invoice)
    for letter in "BCDEFGHIJKLMNOPQRSTUVWXYZ":
        candidate = f"{root}-{letter}"
        if candidate not in existing:
            return candidate
    suffix = 2
    while f"{root}-{suffix}" in existing:
        suffix += 1
    return f"{root}-{suffix}"


def _parse_optional_cents(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Dollar amounts must be valid integer cents.") from exc
    if parsed < 0:
        raise ValueError("Dollar amounts cannot be negative.")
    return parsed


def _extract_facts(body: dict) -> dict:
    facts = dict(body.get("facts") or {}) if isinstance(body.get("facts"), dict) else {}
    for key in _FACT_KEYS:
        if key in body and body[key] not in (None, ""):
            facts[key] = body[key]
    cleaned: dict = {}
    for key, val in facts.items():
        if val in (None, ""):
            continue
        if key == "delta_pct":
            try:
                cleaned[key] = float(val)
            except (TypeError, ValueError) as exc:
                raise ValueError("Variance percent must be a number.") from exc
        elif key in {"days_outstanding", "line_amount_cents", "revisions_billed", "revisions_covered"}:
            try:
                cleaned[key] = int(val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{key} must be an integer.") from exc
        else:
            cleaned[key] = str(val).strip()
    return cleaned


def _facts_from(case: dict) -> dict:
    skip = {
        "id", "vendor", "invoice_number", "invoice_date", "amount_cents",
        "po_amount_cents", "exception_type", "reason", "queue_hint", "facts",
        "evidence", "status", "resolution_action", "resolution_note",
        "resolution_source", "resolved_at",
    }
    return {key: value for key, value in case.items() if key not in skip}


def _public_case(case: dict) -> dict:
    return {
        "id": case["id"],
        "vendor": case["vendor"],
        "invoice_number": case["invoice_number"],
        "invoice_date": case["invoice_date"],
        "amount_cents": case.get("amount_cents"),
        "po_amount_cents": case.get("po_amount_cents"),
        "exception_type": case["exception_type"],
        "reason": case["reason"],
        "queue_hint": case.get("queue_hint") or "",
        "evidence": case.get("evidence") or [],
        "facts": case.get("facts") or _facts_from(case),
        "status": case.get("status"),
        "resolution_action": case.get("resolution_action"),
        "resolution_note": case.get("resolution_note"),
        "resolution_source": case.get("resolution_source"),
        "resolved_at": case.get("resolved_at"),
        "delta_pct": case.get("delta_pct"),
        "work_order": case.get("work_order"),
        "sku": case.get("sku"),
        "reship_ticket": case.get("reship_ticket"),
        "days_outstanding": case.get("days_outstanding"),
        "line_amount_cents": case.get("line_amount_cents"),
        "revisions_billed": case.get("revisions_billed"),
        "revisions_covered": case.get("revisions_covered"),
    }


# Imported by tests that build their own settings. Kept here so app.py stays thin.
os.environ.setdefault("MEMORY_BACKEND", os.environ.get("MEMORY_BACKEND", "auto"))
