"""Open exceptions and the standing resolutions that should already be in memory.

Amounts are integer cents. delta_pct is the overrun or price drift versus the
document the desk is comparing against.
"""

from __future__ import annotations

STANDING_RESOLUTIONS = [
    {
        "document_id": "seed-apex-fuel",
        "timestamp": "2026-01-12T09:30:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Apex Freight Lines"},
        "content": (
            "Apex Freight Lines adds a fuel surcharge after the tender. "
            "Standing resolution code FUEL-OK: if the surcharge is at or under 3 percent "
            "of the purchase order, approve and code FUEL-OK. If the surcharge is over "
            "3 percent, do not approve. Request credit memo CM-FUEL and hold payment. "
            "Recorded by senior analyst Meera Iyer on 12 January 2026 after invoices "
            "APL-3901 and APL-4012."
        ),
    },
    {
        "document_id": "seed-northwind-wrap",
        "timestamp": "2026-02-03T11:00:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Northwind Packaging"},
        "content": (
            "Northwind Packaging often omits the stretch-wrap line. Standing resolution "
            "code NW-WRAP: when a Northwind invoice is missing only a stretch-wrap line, "
            "the amount is under 150 dollars, and a purchase order already exists, approve "
            "and code NW-WRAP. Do not use this for missing freight or missing product lines. "
            "Recorded 3 February 2026 by Meera Iyer."
        ),
    },
    {
        "document_id": "seed-helios-dup",
        "timestamp": "2025-11-19T16:10:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Helios Components"},
        "content": (
            "Helios Components reissues invoices with an -R suffix. An invoice number "
            "ending in -R is a duplicate of the original unless a warehouse reship ticket "
            "starting with WH- is attached. Without that ticket, reject the duplicate and "
            "do not pay. The original invoice remains the one to pay. Recorded 19 November "
            "2025 after HC-1880-R was paid in error."
        ),
    },
    {
        "document_id": "seed-meridian-terms",
        "timestamp": "2026-03-02T08:45:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Meridian Office Supply"},
        "content": (
            "Meridian Office Supply contract says Net 30, but a written exception dated "
            "2 March 2026 sets Meridian to Net 45. Resolution code NET45-MERIDIAN: release "
            "the past-terms hold and pay on day 40. Do not treat day 12 through day 40 as "
            "late. This exception does not apply to other office vendors."
        ),
    },
    {
        "document_id": "seed-kaveri-trueup",
        "timestamp": "2025-12-08T13:20:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Kaveri Cloud Services"},
        "content": (
            "Kaveri Cloud Services annual true-up invoices arrive without a purchase order. "
            "Do not reject them for a missing purchase order. Route the true-up to Priya Shah, "
            "cost center ENG-14, with the true-up schedule attached. Priya approves the annual "
            "true-up. Recorded 8 December 2025."
        ),
    },
    {
        "document_id": "seed-sable-callout",
        "timestamp": "2026-01-22T18:05:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Sable Facilities"},
        "content": (
            "Sable Facilities after-hours callout invoices: if the amount is under 800 dollars "
            "and a work order number is present, approve. If the amount is 800 dollars or more, "
            "route to facilities manager Ravi Menon before payment. Recorded 22 January 2026 "
            "after work order WO-1702."
        ),
    },
    {
        "document_id": "seed-lumen-revision",
        "timestamp": "2025-10-14T10:15:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "Lumen Print"},
        "content": (
            "Lumen Print bills design revisions on a separate invoice. Approve only when the "
            "revision count is covered by a signed statement-of-work addendum. If the invoice "
            "bills more revisions than the addendum covers, request the missing addendum and "
            "do not pay. Recorded 14 October 2025."
        ),
    },
    {
        "document_id": "seed-blueharbor-drift",
        "timestamp": "2026-02-28T12:40:00",
        "context": "standing ap resolution",
        "metadata": {"kind": "standing-resolution", "vendor": "BlueHarbor Seafood"},
        "content": (
            "BlueHarbor Seafood is the cafeteria vendor. Compare the SKU unit price with the "
            "last paid invoice for that SKU. If the increase is under 8 percent, approve and "
            "note PRICE-DRIFT. If the increase is 8 percent or more, hold the invoice and ask "
            "procurement. Recorded 28 February 2026 for shrimp SKU BH-SHR-4."
        ),
    },
]


OPEN_CASES = [
    {
        "id": "brightpath-first",
        "vendor": "Brightpath Catering",
        "invoice_number": "BP-1008",
        "invoice_date": "2026-03-20",
        "amount_cents": 220000,
        "po_amount_cents": None,
        "exception_type": "unknown_vendor",
        "reason": "First invoice from Brightpath Catering. No vendor master record and no purchase order.",
        "queue_hint": "Nothing in memory",
        "facts": {},
        "evidence": [
            "Vendor master has no Brightpath Catering record.",
            "Invoice total is $2,200.00 for a site lunch on 18 March.",
            "No purchase order number is printed on the PDF.",
        ],
    },
    {
        "id": "apex-3",
        "vendor": "Apex Freight Lines",
        "invoice_number": "APL-4419",
        "invoice_date": "2026-03-18",
        "amount_cents": 1236000,
        "po_amount_cents": 1200000,
        "exception_type": "amount_over_po",
        "reason": "Fuel surcharge line FSC-03 was added after the tender.",
        "queue_hint": "On the 3 percent line",
        "facts": {"delta_pct": 3.0},
        "evidence": [
            "Purchase order PO-4401 was issued for $12,000.00.",
            "Invoice total is $12,360.00.",
            "The extra $360.00 is described as a fuel surcharge.",
        ],
    },
    {
        "id": "apex-6",
        "vendor": "Apex Freight Lines",
        "invoice_number": "APL-4488",
        "invoice_date": "2026-03-21",
        "amount_cents": 954000,
        "po_amount_cents": 900000,
        "exception_type": "amount_over_po",
        "reason": "Fuel surcharge on APL-4488 is above the tendered amount.",
        "queue_hint": "Same vendor, over the line",
        "facts": {"delta_pct": 6.0},
        "evidence": [
            "Purchase order PO-4470 was issued for $9,000.00.",
            "Invoice total is $9,540.00.",
            "Fuel surcharge is $540.00, which is 6 percent of the order.",
        ],
    },
    {
        "id": "northwind-wrap",
        "vendor": "Northwind Packaging",
        "invoice_number": "NW-3341",
        "invoice_date": "2026-03-17",
        "amount_cents": 8600,
        "po_amount_cents": 148200,
        "exception_type": "missing_line",
        "reason": "Stretch wrap was invoiced and is not a line on the purchase order.",
        "queue_hint": "Small wrap line",
        "facts": {"line_amount_cents": 8600},
        "evidence": [
            "Purchase order PO-3300 exists for the cartons.",
            "The only unmatched line is stretch wrap at $86.00.",
            "No freight or product line is missing.",
        ],
    },
    {
        "id": "helios-dup",
        "vendor": "Helios Components",
        "invoice_number": "HC-2201-R",
        "invoice_date": "2026-03-16",
        "amount_cents": 640000,
        "po_amount_cents": 640000,
        "exception_type": "duplicate",
        "reason": "Invoice number ends in -R. HC-2201 was already paid on 2 March.",
        "queue_hint": "Reissue suffix",
        "facts": {"reship_ticket": ""},
        "evidence": [
            "HC-2201 was paid on 2 March 2026.",
            "HC-2201-R arrived with the same lines and the same total.",
            "No warehouse reship ticket is attached.",
        ],
    },
    {
        "id": "meridian-terms",
        "vendor": "Meridian Office Supply",
        "invoice_number": "MOS-7782",
        "invoice_date": "2026-03-09",
        "amount_cents": 186500,
        "po_amount_cents": 186500,
        "exception_type": "past_terms",
        "reason": "The contract says Net 30 and this invoice is 12 days old, so the hold fired early.",
        "queue_hint": "Terms exception",
        "facts": {"days_outstanding": 12},
        "evidence": [
            "Contract terms on file: Net 30.",
            "A written exception dated 2 March 2026 is the thing to recall.",
            "Today is day 12. Nothing has been paid yet.",
        ],
    },
    {
        "id": "kaveri-trueup",
        "vendor": "Kaveri Cloud Services",
        "invoice_number": "KCS-ANNUAL-2026",
        "invoice_date": "2026-03-01",
        "amount_cents": 4800000,
        "po_amount_cents": None,
        "exception_type": "missing_po",
        "reason": "Annual true-up invoice arrived with no purchase order number.",
        "queue_hint": "True-up, no PO",
        "facts": {},
        "evidence": [
            "Invoice is labeled annual usage true-up for the engineering org.",
            "No purchase order number is present.",
            "Amount is $48,000.00.",
        ],
    },
    {
        "id": "sable-callout",
        "vendor": "Sable Facilities",
        "invoice_number": "SF-902",
        "invoice_date": "2026-03-15",
        "amount_cents": 64000,
        "po_amount_cents": None,
        "exception_type": "after_hours",
        "reason": "After-hours callout with work order WO-1884.",
        "queue_hint": "Under the callout cap",
        "facts": {"work_order": "WO-1884"},
        "evidence": [
            "Work order WO-1884 is on the invoice.",
            "Callout total is $640.00.",
            "The work was a weekend pump reset at the dock.",
        ],
    },
    {
        "id": "lumen-revision",
        "vendor": "Lumen Print",
        "invoice_number": "LP-551",
        "invoice_date": "2026-03-14",
        "amount_cents": 90000,
        "po_amount_cents": 45000,
        "exception_type": "uncovered_revision",
        "reason": "Design revision invoice bills 2 revisions. The signed addendum covers 1.",
        "queue_hint": "Revision past the addendum",
        "facts": {"revisions_billed": 2, "revisions_covered": 1},
        "evidence": [
            "Signed addendum A-3 covers 1 design revision.",
            "LP-551 bills 2 revisions at $450.00 each.",
            "No later addendum is in the file.",
        ],
    },
    {
        "id": "blueharbor-drift",
        "vendor": "BlueHarbor Seafood",
        "invoice_number": "BH-331",
        "invoice_date": "2026-03-19",
        "amount_cents": 424000,
        "po_amount_cents": 400000,
        "exception_type": "price_drift",
        "reason": "Shrimp SKU BH-SHR-4 is 6 percent above the last paid invoice.",
        "queue_hint": "Price drift under 8 percent",
        "facts": {"delta_pct": 6.0, "sku": "BH-SHR-4"},
        "evidence": [
            "Last paid unit price for BH-SHR-4 was $40.00 per case.",
            "This invoice is $42.40 per case.",
            "The increase is 6 percent.",
        ],
    },
]
