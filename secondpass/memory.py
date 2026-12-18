"""Hindsight retain / recall / reflect, plus a local stand-in with the same shape.

The stand-in exists so the desk can be tested and demoed before a bank is
configured. It is keyword overlap. It is not a substitute for Hindsight's
extraction, graph, or temporal retrieval, and the UI says which one is live.
"""

from __future__ import annotations

import os
import re
from datetime import datetime

from secondpass.cases import STANDING_RESOLUTIONS
from secondpass.store import Store

BANK_NAME = "SecondPass AP desk"
RETAIN_MISSION = (
    "Extract vendor names, invoice numbers, exception types, amounts, resolution "
    "codes, approvers, and the condition under which a resolution applies. Ignore "
    "greetings and email signatures."
)
REFLECT_MISSION = (
    "You are the accounts payable exception desk. You cite prior resolutions and "
    "you do not invent payment terms, approvers, or approval codes. If no recalled "
    "resolution applies, you say so and you tell the analyst to escalate."
)
DIRECTIVES = [
    (
        "No invented terms",
        "Never approve, short-pay, or invent a payment term unless a recalled resolution states that condition.",
    ),
    (
        "Duplicates stay unpaid",
        "Do not tell the analyst to pay a duplicate invoice unless a recalled resolution allows that specific document.",
    ),
    (
        "Escalate when nothing applies",
        "If no prior resolution applies to this vendor and exception, the answer is to escalate.",
    ),
]

_STOP = {
    "the", "and", "for", "with", "that", "this", "was", "were", "are", "from",
    "after", "before", "only", "when", "under", "over", "than", "them", "they",
    "does", "not", "pay", "paid", "payment", "invoice", "invoices", "amount",
    "vendor", "missing", "line", "recorded", "senior", "analyst", "dollars",
    "percent", "standing", "resolution", "code", "approve", "request", "hold",
    "route", "same", "into", "onto", "your", "have", "has", "had", "been",
    "will", "per", "via", "its", "their", "desk", "exception", "type", "none",
    "variance", "work", "order",
}


def build_memory(store: Store, backend: str, bank_id: str, base_url: str, api_key: str):
    chosen = backend
    if backend == "auto":
        chosen = "hindsight" if api_key else "local"
    if chosen == "hindsight":
        try:
            memory = HindsightMemory(bank_id=bank_id, base_url=base_url, api_key=api_key)
            memory.ensure_bank()
            memory.seed()
            return memory
        except Exception as exc:
            local = LocalMemory(store)
            local.backend = "local"
            local.warning = f"Hindsight is not reachable ({exc}). Using the local stand-in."
            local.seed()
            return local
    local = LocalMemory(store)
    local.seed()
    return local


class LocalMemory:
    backend = "local"
    warning = ""

    def __init__(self, store: Store):
        self.store = store

    def seed(self) -> int:
        for item in STANDING_RESOLUTIONS:
            self.retain(
                content=item["content"],
                context=item["context"],
                document_id=item["document_id"],
                metadata=item["metadata"],
                memory_type="world",
            )
        return len(STANDING_RESOLUTIONS)

    def recall(self, query: str, vendor: str | None = None, budget: str = "mid") -> list[dict]:
        del budget  # the stand-in has no retrieval budget
        query_tokens = _tokens(query)
        if not query_tokens:
            return []
        ranked = []
        min_score = 4 if vendor else min(4, len(query_tokens))
        for item in self.store.list_memories():
            overlap = query_tokens & _tokens(item["text"])
            score = len(overlap)
            if vendor and vendor.lower() in item["text"].lower():
                score += 5
            elif vendor:
                score = int(score * 0.25)
            if score >= min_score:
                ranked.append((score, item))
        ranked.sort(
            key=lambda pair: (
                1
                if (
                    pair[1]["type"] == "world"
                    and (not vendor or vendor.lower() in pair[1]["text"].lower())
                )
                else 0,
                pair[0],
            ),
            reverse=True,
        )
        results = []
        for score, item in ranked[:5]:
            results.append(
                {
                    "text": item["text"],
                    "type": item["type"],
                    "document_id": item["document_id"],
                    "score": score,
                }
            )
        return results

    def retain(
        self,
        content: str,
        context: str,
        document_id: str,
        metadata: dict | None = None,
        memory_type: str = "experience",
    ) -> str:
        self.store.upsert_memory(
            document_id=document_id,
            content=content,
            context=context,
            metadata=metadata or {},
            memory_type=memory_type,
        )
        return document_id

    def list_memories(self, limit: int = 100) -> list[dict]:
        return self.store.list_memories()[:limit]

    def reflect(self, query: str, context: str = "") -> str | None:
        del context
        fields = _parse_reflect_prompt(query)
        vendor = fields.get("vendor", "")
        invoice = fields.get("invoice", "")
        exception_type = fields.get("exception_type", "").replace("_", " ")
        action = fields.get("action", "escalate")
        code = fields.get("code", "none")
        rationale = fields.get("rationale", "").strip()
        amount = fields.get("amount", "")
        po_amount = fields.get("po_amount", "")

        if not vendor and not rationale:
            return None

        recalled = self.recall(
            f"{vendor} {invoice} {exception_type} {fields.get('reason', '')}",
            vendor=vendor or None,
        )
        citation = ""
        if recalled:
            top = recalled[0]
            doc_id = top.get("document_id") or "memory"
            kind = "standing policy" if top.get("type") == "world" else "prior desk note"
            citation = f" Grounded in recalled {kind} ({doc_id})."

        header = f"{vendor} {invoice}".strip()
        totals = ""
        if amount and amount != "none":
            totals = f" ({amount}" + (f" vs. PO {po_amount}" if po_amount and po_amount != "none" else "") + ")"

        action_text = action.replace("_", " ")
        code_text = f" using code {code}" if code and code.lower() != "none" else ""
        if action == "escalate" and not recalled:
            return (
                f"{header}{totals}: No prior resolution in the memory bank applies to this "
                f"{exception_type or 'exception'}. Escalate to a senior analyst; do not approve "
                "or invent a payment term."
            )

        body = rationale.rstrip(".") + "." if rationale else ""
        return (
            f"{header}{totals}: Recommended action is {action_text}{code_text}. "
            f"{body}{citation}"
        ).strip()

    def status(self) -> dict:
        return {
            "backend": "local",
            "label": "Local recall stand-in",
            "warning": self.warning,
            "bank_id": None,
        }


class HindsightMemory:
    backend = "hindsight"
    warning = ""

    def __init__(self, bank_id: str, base_url: str, api_key: str):
        from hindsight_client import Hindsight

        self.bank_id = bank_id
        self.client = Hindsight(base_url=base_url, api_key=api_key, timeout=60.0)

    def ensure_bank(self) -> None:
        disposition = {"skepticism": 4, "literalism": 5, "empathy": 2}
        attempts = [
            {
                "bank_id": self.bank_id,
                "name": BANK_NAME,
                "background": REFLECT_MISSION,
                "disposition": disposition,
            },
            {"bank_id": self.bank_id, "name": BANK_NAME},
            {"bank_id": self.bank_id},
        ]
        last_type_error = None
        for kwargs in attempts:
            try:
                self.client.create_bank(**kwargs)
                break
            except TypeError as exc:
                last_type_error = exc
                continue
            except Exception:
                # The bank may already exist. Recall will fail later if the key is bad.
                break
        else:
            if last_type_error is not None:
                raise last_type_error
        self._configure()

    def _configure(self) -> None:
        try:
            self.client.update_bank_config(
                self.bank_id,
                reflect_mission=REFLECT_MISSION,
                retain_mission=RETAIN_MISSION,
                disposition_skepticism=4,
                disposition_literalism=5,
                disposition_empathy=2,
            )
        except Exception:
            # Older clients still retain and recall without the config call.
            pass
        create_directive = getattr(self.client, "create_directive", None)
        if create_directive is None:
            return
        for name, content in DIRECTIVES:
            try:
                create_directive(bank_id=self.bank_id, name=name, content=content, priority=10)
            except Exception:
                continue

    def seed(self) -> int:
        if os.environ.get("SECOND_PASS_RESEED") != "1" and self._already_seeded():
            return 0
        for item in STANDING_RESOLUTIONS:
            kwargs = {
                "bank_id": self.bank_id,
                "content": item["content"],
                "context": item["context"],
                "document_id": item["document_id"],
                "metadata": item["metadata"],
            }
            try:
                kwargs["timestamp"] = datetime.fromisoformat(item["timestamp"])
                self.client.retain(**kwargs)
            except TypeError:
                kwargs.pop("timestamp", None)
                self.client.retain(**kwargs)
        return len(STANDING_RESOLUTIONS)

    def _already_seeded(self) -> bool:
        # A prior boot in this process is not persisted on the bank. Seeding is
        # idempotent by document_id when the server honors it, and repeating the
        # eight standing resolutions is acceptable for a desk demo. Skip only
        # when the caller set a sentinel via list, best-effort.
        try:
            listed = self.client.list_memories(bank_id=self.bank_id, limit=1)
        except Exception:
            return False
        total = getattr(listed, "total", None)
        if total is None and isinstance(listed, dict):
            total = listed.get("total")
        return bool(total)

    def recall(self, query: str, vendor: str | None = None, budget: str = "mid") -> list[dict]:
        text = query if not vendor else f"{vendor}. {query}"
        response = self.client.recall(
            bank_id=self.bank_id,
            query=text,
            budget=budget,
            max_tokens=2048,
        )
        return _normalize_results(response)

    def retain(
        self,
        content: str,
        context: str,
        document_id: str,
        metadata: dict | None = None,
        memory_type: str = "experience",
    ) -> str:
        del memory_type
        self.client.retain(
            bank_id=self.bank_id,
            content=content,
            context=context,
            document_id=document_id,
            metadata=metadata or {},
        )
        return document_id

    def list_memories(self, limit: int = 100) -> list[dict]:
        try:
            response = self.client.list_memories(bank_id=self.bank_id, limit=limit)
        except Exception:
            return []
        items = getattr(response, "items", None)
        if items is None:
            items = getattr(response, "results", None)
        if items is None and isinstance(response, dict):
            items = response.get("items") or response.get("results") or []
        return _normalize_items(items or [], include_meta=True)

    def reflect(self, query: str, context: str = "") -> str | None:
        response = self.client.reflect(
            bank_id=self.bank_id,
            query=query,
            budget="low",
            context=context or "SecondPass accounts payable exception desk",
        )
        text = getattr(response, "text", None)
        if text is None and isinstance(response, dict):
            text = response.get("text")
        return text or None

    def status(self) -> dict:
        return {
            "backend": "hindsight",
            "label": "Hindsight",
            "warning": self.warning,
            "bank_id": self.bank_id,
        }


def _normalize_results(response) -> list[dict]:
    results = getattr(response, "results", None)
    if results is None and isinstance(response, dict):
        results = response.get("results") or []
    return _normalize_items(results or [], include_meta=False)


def _normalize_items(items, include_meta: bool = False) -> list[dict]:
    normalized = []
    for item in items:
        if isinstance(item, dict):
            text = item.get("text") or item.get("content") or ""
            memory_type = item.get("type") or "world"
            document_id = item.get("document_id") or item.get("id") or ""
            context = item.get("context") or ""
            created_at = item.get("created_at") or ""
        else:
            text = getattr(item, "text", "") or getattr(item, "content", "") or ""
            memory_type = getattr(item, "type", None) or "world"
            document_id = getattr(item, "document_id", None) or getattr(item, "id", "") or ""
            context = getattr(item, "context", "") or ""
            created_at = str(getattr(item, "created_at", "") or "")
        if text:
            entry = {
                "text": text,
                "type": str(memory_type),
                "document_id": str(document_id),
            }
            if include_meta:
                entry["context"] = str(context)
                entry["created_at"] = created_at
            normalized.append(entry)
    return normalized


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9-]{2,}", text.lower())
    return {word for word in words if word not in _STOP}


def _parse_reflect_prompt(query: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    patterns = {
        "vendor": r"^Vendor:\s*(.+)$",
        "invoice": r"^Invoice:\s*(.+)$",
        "exception_type": r"^Exception type:\s*(.+)$",
        "reason": r"^Reason:\s*(.+)$",
        "amount": r"^Invoice amount:\s*(.+)$",
        "po_amount": r"^Purchase order amount:\s*(.+)$",
        "rationale": r"^Rule rationale:\s*(.+)$",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, query, re.MULTILINE)
        if match:
            parsed[key] = match.group(1).strip()
    rec_match = re.search(
        r"recommends action\s+([a-z_]+)\s+with code\s+([^\.\n]+)",
        query,
        re.IGNORECASE,
    )
    if rec_match:
        parsed["action"] = rec_match.group(1).strip()
        parsed["code"] = rec_match.group(2).strip()
    return parsed
