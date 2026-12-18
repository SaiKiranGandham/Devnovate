"""Turn recalled resolutions into one action.

The model is not asked to pick the action. A standing policy fires only when
the recalled text actually contains that policy. Otherwise the desk escalates,
or it quotes a resolution this desk retained earlier and still waits for a click.
"""

from __future__ import annotations

import re

ACTIONS = {
    "approve": "Approve and pay",
    "request_credit_memo": "Request a credit memo",
    "reject_duplicate": "Reject as duplicate",
    "route": "Route to the named approver",
    "request_document": "Request the missing document",
    "escalate": "Escalate to a senior analyst",
}

_PRIOR_ACTION = re.compile(r"resolution:\s*([a-z_]+)", re.IGNORECASE)
_PRIOR_NOTE = re.compile(r"analyst note:\s*(.+)$", re.IGNORECASE | re.DOTALL)


def recall_query(case: dict) -> str:
    parts = [
        case["vendor"],
        case["invoice_number"],
        case["exception_type"].replace("_", " "),
        case["reason"],
    ]
    if case.get("delta_pct") is not None:
        parts.append(f"{case['delta_pct']} percent variance")
    if case.get("work_order"):
        parts.append(f"work order {case['work_order']}")
    if case.get("reship_ticket"):
        parts.append(f"reship ticket {case['reship_ticket']}")
    if case.get("sku"):
        parts.append(f"SKU {case['sku']}")
    return " ".join(parts)


def reflect_query(case: dict, recommendation: dict) -> str:
    amount = _money(case.get("amount_cents"))
    po = _money(case.get("po_amount_cents"))
    return (
        "An accounts payable analyst opened this exception and needs a short note.\n"
        f"Vendor: {case['vendor']}\n"
        f"Invoice: {case['invoice_number']}\n"
        f"Exception type: {case['exception_type']}\n"
        f"Reason: {case['reason']}\n"
        f"Invoice amount: {amount}\n"
        f"Purchase order amount: {po}\n"
        f"The rule layer recommends action {recommendation['action']} "
        f"with code {recommendation.get('code') or 'none'}.\n"
        f"Rule rationale: {recommendation['rationale']}\n\n"
        "Write the note an analyst can paste into the file. Cite the prior resolution "
        "if one was retained. Do not change the recommended action. Do not invent a "
        "payment term, an approver, or a code that was not recalled. If no prior "
        "resolution applies, say that plainly and tell the analyst to escalate."
    )


def decide(
    case: dict,
    memories: list[dict] | None,
    used_bank: bool | None = None,
) -> dict:
    memories = memories or []
    blob = "\n".join(item.get("text", "") for item in memories).lower()
    bank_consulted = bool(blob.strip()) if used_bank is None else used_bank
    if not blob.strip():
        return _no_memory(case, used_bank=bank_consulted)

    policy = _standing_policy(case, blob)
    if policy is not None:
        return _with_memory(policy, source="standing_policy", memories=memories)

    prior = _prior_case(case, memories)
    if prior is not None:
        return _with_memory(prior, source="prior_case", memories=memories)

    return _no_memory(case, used_bank=True)


def resolution_memory(case: dict, action: str, note: str, recommended_action: str) -> str:
    override = ""
    if action != recommended_action:
        override = (
            f" The analyst overrode the recommendation, which was {recommended_action}."
        )
    reason = str(case["reason"]).strip().rstrip(".")
    cleaned_note = note.strip().rstrip(".")
    return (
        f"{case['vendor']} invoice {case['invoice_number']}. "
        f"exception_type={case['exception_type']}. "
        f"Reason: {reason}. "
        f"Resolution: {action}. "
        f"Analyst note: {cleaned_note}.{override}"
    )


def _standing_policy(case: dict, blob: str) -> dict | None:
    vendor = case["vendor"]

    if vendor == "Apex Freight Lines" and "fuel" in case["reason"].lower():
        if "fuel-ok" in blob and "apex freight" in blob and case.get("delta_pct") is not None:
            delta = float(case["delta_pct"])
            if delta <= 3:
                return {
                    "action": "approve",
                    "code": "FUEL-OK",
                    "title": "Fuel surcharge is inside the standing limit",
                    "rationale": (
                        f"Apex Freight is cleared for a fuel surcharge at or under 3 percent "
                        f"of the purchase order. This invoice is {delta:.1f} percent over."
                    ),
                    "because": "Recalled standing resolution FUEL-OK.",
                }
            return {
                "action": "request_credit_memo",
                "code": "CM-FUEL",
                "title": "Fuel surcharge is over the standing limit",
                "rationale": (
                    f"The same Apex resolution that clears a surcharge at or under 3 percent "
                    f"says to request credit memo CM-FUEL above that. This invoice is "
                    f"{delta:.1f} percent over."
                ),
                "because": "Recalled standing resolution FUEL-OK, over the limit.",
            }

    if (
        vendor == "Northwind Packaging"
        and case["exception_type"] == "missing_line"
        and "nw-wrap" in blob
    ):
        if "stretch" in case["reason"].lower() or "wrap" in case["reason"].lower():
            line_cents = int(case.get("line_amount_cents") or case.get("amount_cents") or 0)
            if line_cents < 15000:
                return {
                    "action": "approve",
                    "code": "NW-WRAP",
                    "title": "Unmatched stretch wrap is under the standing cap",
                    "rationale": (
                        "Northwind wrap lines under $150 are approved with NW-WRAP when the "
                        "purchase order already exists and no product line is missing."
                    ),
                    "because": "Recalled standing resolution NW-WRAP.",
                }
            return {
                "action": "escalate",
                "code": None,
                "title": "Stretch wrap line meets or exceeds the $150 cap",
                "rationale": (
                    f"Northwind stretch-wrap lines are only cleared under $150 (NW-WRAP). "
                    f"This line is {_money(line_cents)}, so escalate for review."
                ),
                "because": "Recalled standing resolution NW-WRAP, at or over the $150 cap.",
            }
        return {
            "action": "escalate",
            "code": None,
            "title": "Unmatched line is not stretch wrap",
            "rationale": (
                "Standing resolution NW-WRAP explicitly excludes missing freight or "
                "product lines. Escalate for purchase-order matching."
            ),
            "because": "Recalled standing resolution NW-WRAP, excluded line type.",
        }

    if vendor == "Helios Components" and str(case["invoice_number"]).endswith("-R"):
        if "duplicate" in blob and "helio" in blob:
            if str(case.get("reship_ticket") or "").upper().startswith("WH-"):
                return {
                    "action": "escalate",
                    "code": None,
                    "title": "A reship ticket is attached. A person still has to read it.",
                    "rationale": (
                        "The Helios resolution rejects an -R invoice unless a WH- ticket "
                        "is attached. A ticket is present, and that is not an automatic payment."
                    ),
                    "because": "Recalled Helios duplicate resolution, with a ticket to read.",
                }
            return {
                "action": "reject_duplicate",
                "code": "HELIOS-R",
                "title": "This is a Helios reissue without a reship ticket",
                "rationale": (
                    f"{case['invoice_number']} ends in -R and no warehouse reship ticket "
                    "is attached. The recalled resolution says not to pay it."
                ),
                "because": "Recalled Helios duplicate resolution.",
            }

    if vendor == "Meridian Office Supply" and case["exception_type"] == "past_terms":
        if "net45-meridian" in blob:
            days = case.get("days_outstanding")
            if days is not None and int(days) > 45:
                return {
                    "action": "escalate",
                    "code": "NET45-MERIDIAN",
                    "title": "Meridian invoice is past the Net 45 exception",
                    "rationale": (
                        f"Meridian has a written Net 45 exception (NET45-MERIDIAN), but this "
                        f"invoice is at day {int(days)}, which exceeds 45 days."
                    ),
                    "because": "Recalled resolution NET45-MERIDIAN, beyond 45 days.",
                }
            return {
                "action": "approve",
                "code": "NET45-MERIDIAN",
                "title": "Meridian is on the written Net 45 exception",
                "rationale": (
                    "The contract still says Net 30. The recalled exception says to release "
                    "the hold and pay Meridian on day 40. Day "
                    f"{days if days is not None else '—'} is not late under that exception."
                ),
                "because": "Recalled resolution NET45-MERIDIAN.",
            }

    if vendor == "Kaveri Cloud Services" and case["exception_type"] == "missing_po":
        if "priya shah" in blob and "eng-14" in blob and "true-up" in blob:
            return {
                "action": "route",
                "code": "ENG-14",
                "title": "Route the true-up to Priya Shah",
                "rationale": (
                    "Kaveri annual true-ups arrive without a purchase order. The recalled "
                    "resolution says not to reject them. Route this one to Priya Shah, "
                    "cost center ENG-14."
                ),
                "because": "Recalled Kaveri true-up resolution.",
            }

    if vendor == "Sable Facilities" and case["exception_type"] == "after_hours":
        if "sable facilities" in blob and "800" in blob:
            if not case.get("work_order"):
                return {
                    "action": "escalate",
                    "code": None,
                    "title": "After-hours callout is missing a work order",
                    "rationale": (
                        "The Sable Facilities callout policy requires a work order number on "
                        "the invoice before clearing under $800 or routing to Ravi Menon."
                    ),
                    "because": "Recalled Sable callout resolution, missing work order.",
                }
            amount = int(case.get("amount_cents") or 0)
            if amount < 80000:
                return {
                    "action": "approve",
                    "code": "SABLE-WO",
                    "title": "Callout is under $800 and has a work order",
                    "rationale": (
                        f"Work order {case['work_order']} is on the invoice and the amount "
                        "is under the $800 callout cap from the Sable resolution."
                    ),
                    "because": "Recalled Sable callout resolution.",
                }
            return {
                "action": "route",
                "code": "RAVI-MENON",
                "title": "Callout is at or over $800",
                "rationale": (
                    "The Sable resolution sends callouts of $800 or more to Ravi Menon "
                    "before anyone pays them."
                ),
                "because": "Recalled Sable callout resolution, over the cap.",
            }

    if vendor == "Lumen Print" and case["exception_type"] == "uncovered_revision":
        if "addendum" in blob and "lumen print" in blob:
            billed = int(case.get("revisions_billed") or 0)
            covered = int(case.get("revisions_covered") or 0)
            if billed > covered:
                return {
                    "action": "request_document",
                    "code": "LUMEN-ADDENDUM",
                    "title": "The invoice bills revisions the addendum does not cover",
                    "rationale": (
                        f"Lumen billed {billed} revisions and the signed addendum covers "
                        f"{covered}. The recalled resolution says to request the missing "
                        "addendum and not to pay."
                    ),
                    "because": "Recalled Lumen revision resolution.",
                }
            return {
                "action": "approve",
                "code": "LUMEN-ADDENDUM",
                "title": "The billed revisions are covered",
                "rationale": "The signed addendum covers the revisions on this invoice.",
                "because": "Recalled Lumen revision resolution.",
            }

    if vendor == "BlueHarbor Seafood" and case["exception_type"] == "price_drift":
        if "price-drift" in blob and "blueharbor" in blob and case.get("delta_pct") is not None:
            delta = float(case["delta_pct"])
            if delta < 8:
                return {
                    "action": "approve",
                    "code": "PRICE-DRIFT",
                    "title": "SKU increase is under the 8 percent hold",
                    "rationale": (
                        f"{case.get('sku', 'This SKU')} is {delta:.1f} percent above the last "
                        "paid invoice. The BlueHarbor resolution says to approve and note "
                        "PRICE-DRIFT under 8 percent."
                    ),
                    "because": "Recalled BlueHarbor price resolution.",
                }
            return {
                "action": "escalate",
                "code": "PRICE-DRIFT",
                "title": "SKU increase hits the procurement hold",
                "rationale": (
                    f"The increase is {delta:.1f} percent. The recalled resolution says to "
                    "hold at 8 percent or more and ask procurement."
                ),
                "because": "Recalled BlueHarbor price resolution, at the hold.",
            }

    return None


def _prior_case(case: dict, memories: list[dict]) -> dict | None:
    vendor = case["vendor"].lower()
    marker = f"exception_type={case['exception_type']}".lower()
    for item in memories:
        text = item.get("text") or ""
        lowered = text.lower()
        if vendor not in lowered or marker not in lowered:
            continue
        match = _PRIOR_ACTION.search(text)
        if match is None:
            continue
        action = match.group(1).lower()
        if action not in ACTIONS:
            continue
        note_match = _PRIOR_NOTE.search(text)
        quoted = note_match.group(1).strip() if note_match else text.strip()
        return {
            "action": action,
            "code": None,
            "title": "A previous pass on this vendor is in memory",
            "rationale": (
                "There is no standing policy for this vendor. The last time this desk "
                f"closed the same exception type, the note was: {quoted}"
            ),
            "because": "Recalled a resolution retained by this desk. It still needs a confirmation.",
        }
    return None


def _no_memory(case: dict, used_bank: bool) -> dict:
    if used_bank:
        title = "Nothing recalled applies to this invoice"
        rationale = (
            f"Memory was searched for {case['vendor']} and nothing in it states a "
            "resolution for this exception. SecondPass will not invent one."
        )
        because = "Recall returned no applicable resolution."
    else:
        title = "No memory was consulted"
        rationale = (
            f"{case['vendor']} {case['invoice_number']} is an unmatched exception. "
            "With nothing recalled, the only action is to escalate."
        )
        because = "Recall was skipped."
    return {
        "action": "escalate",
        "action_label": ACTIONS["escalate"],
        "code": None,
        "source": "no_memory",
        "title": title,
        "rationale": rationale,
        "because": because,
        "checklist": [
            "Confirm the vendor master record exists.",
            "Match the invoice to a purchase order line by line.",
            "Check whether this invoice number was already paid.",
            "Do not invent a payment term or an approval code.",
            "Hand the file to the senior on the desk.",
        ],
    }


def _with_memory(policy: dict, source: str, memories: list[dict]) -> dict:
    action = policy["action"]
    return {
        "action": action,
        "action_label": ACTIONS[action],
        "code": policy.get("code"),
        "source": source,
        "title": policy["title"],
        "rationale": policy["rationale"],
        "because": policy["because"],
        "checklist": [],
        "memory_count": len(memories),
    }


def _money(cents: int | None) -> str:
    if cents is None:
        return "none"
    return f"${cents / 100:,.2f}"
