from tempfile import TemporaryDirectory

from secondpass.agent import decide, recall_query
from secondpass.cases import OPEN_CASES, STANDING_RESOLUTIONS
from secondpass.cli import main as cli_main
from secondpass.config import Settings
from secondpass.memory import LocalMemory
from secondpass.store import Store
from secondpass.web import create_app


def _case(case_id: str) -> dict:
    raw = next(item for item in OPEN_CASES if item["id"] == case_id)
    case = dict(raw)
    case.update(raw.get("facts") or {})
    return case


def _memory_text(document_id: str) -> str:
    return next(item["content"] for item in STANDING_RESOLUTIONS if item["document_id"] == document_id)


def test_apex_on_the_line_approves_and_over_the_line_does_not():
    fuel = [{"text": _memory_text("seed-apex-fuel"), "type": "world"}]
    on_the_line = decide(_case("apex-3"), fuel)
    over = decide(_case("apex-6"), fuel)
    assert on_the_line["action"] == "approve"
    assert on_the_line["code"] == "FUEL-OK"
    assert over["action"] == "request_credit_memo"
    assert over["code"] == "CM-FUEL"


def test_same_invoice_escalates_when_recall_is_skipped():
    decision = decide(_case("apex-3"), [])
    assert decision["action"] == "escalate"
    assert decision["source"] == "no_memory"
    assert decision["checklist"]


def test_policy_does_not_fire_without_its_code_in_memory():
    unrelated = [{"text": "Apex Freight Lines once asked about a lost pallet.", "type": "world"}]
    decision = decide(_case("apex-3"), unrelated)
    assert decision["action"] == "escalate"
    assert decision["source"] == "no_memory"


def test_known_exception_actions():
    expectations = {
        "northwind-wrap": ("approve", "NW-WRAP", "seed-northwind-wrap"),
        "helios-dup": ("reject_duplicate", "HELIOS-R", "seed-helios-dup"),
        "meridian-terms": ("approve", "NET45-MERIDIAN", "seed-meridian-terms"),
        "kaveri-trueup": ("route", "ENG-14", "seed-kaveri-trueup"),
        "sable-callout": ("approve", "SABLE-WO", "seed-sable-callout"),
        "lumen-revision": ("request_document", "LUMEN-ADDENDUM", "seed-lumen-revision"),
        "blueharbor-drift": ("approve", "PRICE-DRIFT", "seed-blueharbor-drift"),
    }
    for case_id, (action, code, seed_id) in expectations.items():
        decision = decide(_case(case_id), [{"text": _memory_text(seed_id), "type": "world"}])
        assert decision["action"] == action, case_id
        assert decision["code"] == code, case_id


def test_unknown_vendor_stays_an_escalation():
    everything = [{"text": item["content"], "type": "world"} for item in STANDING_RESOLUTIONS]
    decision = decide(_case("brightpath-first"), everything)
    assert decision["action"] == "escalate"


def test_a_large_sable_callout_is_routed_not_approved():
    case = _case("sable-callout")
    case["amount_cents"] = 125000
    decision = decide(case, [{"text": _memory_text("seed-sable-callout"), "type": "world"}])
    assert decision["action"] == "route"
    assert decision["code"] == "RAVI-MENON"


def test_prior_desk_note_is_quoted_and_not_treated_as_a_standing_policy(tmp_path):
    store = Store(tmp_path / "desk.db")
    memory = LocalMemory(store)
    memory.seed()
    case = _case("brightpath-first")
    memory.retain(
        content=(
            "Brightpath Catering invoice BP-1008. exception_type=unknown_vendor. "
            "Reason: First invoice from Brightpath Catering. "
            "Resolution: escalate. "
            "Analyst note: Hold payment until procurement creates the vendor master."
        ),
        context="analyst confirmed resolution",
        document_id="desk-brightpath-first",
        metadata={"vendor": "Brightpath Catering"},
    )
    hits = memory.recall(
        "Brightpath Catering BP-1008-B unknown vendor First invoice from Brightpath Catering.",
        vendor="Brightpath Catering",
    )
    decision = decide(case, hits)
    assert decision["source"] == "prior_case"
    assert decision["action"] == "escalate"
    assert "vendor master" in decision["rationale"]
    assert decision["code"] is None


def test_local_recall_finds_apex_and_not_the_unknown_vendor(tmp_path):
    store = Store(tmp_path / "desk.db")
    memory = LocalMemory(store)
    memory.seed()
    apex = memory.recall(
        "Apex Freight Lines APL-4419 amount over po Fuel surcharge line FSC-03 was added after the tender. 3.0 percent variance",
        vendor="Apex Freight Lines",
    )
    bright = memory.recall(
        "Brightpath Catering BP-1008 unknown vendor First invoice from Brightpath Catering. No vendor master record and no purchase order.",
        vendor="Brightpath Catering",
    )
    assert any("FUEL-OK" in item["text"] for item in apex)
    assert bright == []


def test_http_flow_shows_before_and_after(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "desk.db"),
        backend="local",
        bank_id="secondpass-ap",
        base_url="https://api.hindsight.vectorize.io",
        api_key="",
    )
    client = create_app(settings).test_client()

    cold = client.post("/api/cases/apex-3/review", json={"use_memory": False}).get_json()
    warm = client.post("/api/cases/apex-3/review", json={"use_memory": True}).get_json()
    over = client.post("/api/cases/apex-6/review", json={"use_memory": True}).get_json()
    assert cold["recommendation"]["action"] == "escalate"
    assert cold["memories"] == []
    assert warm["recommendation"]["action"] == "approve"
    assert warm["recommendation"]["code"] == "FUEL-OK"
    assert any("FUEL-OK" in item["text"] for item in warm["memories"])
    assert over["recommendation"]["action"] == "request_credit_memo"

    first = client.post(
        "/api/cases/brightpath-first/resolve",
        json={
            "action": "escalate",
            "note": "Hold payment until procurement creates the vendor master.",
            "recommended_action": "escalate",
            "source": "no_memory",
        },
    )
    assert first.status_code == 200
    assert "Resolution: escalate" in first.get_json()["retained"]["content"]

    follow = client.post("/api/cases/brightpath-first/similar").get_json()["case"]
    reviewed = client.post(f"/api/cases/{follow['id']}/review", json={"use_memory": True}).get_json()
    assert reviewed["recommendation"]["source"] == "prior_case"
    assert "vendor master" in reviewed["recommendation"]["rationale"]

    health = client.get("/api/health").get_json()
    assert health["backend"] == "local"


def test_store_memory_mode_and_tempdir_cleanup():
    with Store(":memory:") as mem_store:
        mem_store.seed_cases(OPEN_CASES)
        cases = mem_store.list_cases()
        assert len(cases) == len(OPEN_CASES)
        assert cases[0]["id"] == "brightpath-first"

    with TemporaryDirectory() as tmp:
        with Store(f"{tmp}/desk.db") as disk_store:
            disk_store.seed_cases(OPEN_CASES)
            assert disk_store.get_case("apex-3") is not None


def test_cli_runs_cleanly(capsys):
    cli_main()
    out = capsys.readouterr().out
    assert "Nothing recalled applies to this invoice" in out
    assert "code=FUEL-OK" in out
    assert "code=CM-FUEL" in out
    assert "A previous pass on this vendor is in memory" in out


def test_decide_distinguishes_skipped_recall_from_empty_recall():
    skipped = decide(_case("apex-3"), [], used_bank=False)
    empty = decide(_case("brightpath-first"), [], used_bank=True)
    assert skipped["title"] == "No memory was consulted"
    assert empty["title"] == "Nothing recalled applies to this invoice"


def test_remaining_standing_policy_boundaries():
    northwind_over = _case("northwind-wrap")
    northwind_over["line_amount_cents"] = 15000
    assert decide(northwind_over, [{"text": _memory_text("seed-northwind-wrap"), "type": "world"}])["action"] == "escalate"

    northwind_freight = _case("northwind-wrap")
    northwind_freight["reason"] = "Freight line is missing from the purchase order."
    assert decide(northwind_freight, [{"text": _memory_text("seed-northwind-wrap"), "type": "world"}])["action"] == "escalate"

    helios_ticket = _case("helios-dup")
    helios_ticket["reship_ticket"] = "WH-412"
    res = decide(helios_ticket, [{"text": _memory_text("seed-helios-dup"), "type": "world"}])
    assert res["action"] == "escalate"
    assert res["code"] is None

    meridian_late = _case("meridian-terms")
    meridian_late["days_outstanding"] = 50
    res_late = decide(meridian_late, [{"text": _memory_text("seed-meridian-terms"), "type": "world"}])
    assert res_late["action"] == "escalate"
    assert res_late["code"] == "NET45-MERIDIAN"

    sable_missing_wo = _case("sable-callout")
    sable_missing_wo["work_order"] = ""
    assert decide(sable_missing_wo, [{"text": _memory_text("seed-sable-callout"), "type": "world"}])["action"] == "escalate"

    lumen_ok = _case("lumen-revision")
    lumen_ok["revisions_billed"] = 1
    lumen_ok["revisions_covered"] = 1
    res_lumen = decide(lumen_ok, [{"text": _memory_text("seed-lumen-revision"), "type": "world"}])
    assert res_lumen["action"] == "approve"
    assert res_lumen["code"] == "LUMEN-ADDENDUM"

    blue_over = _case("blueharbor-drift")
    blue_over["delta_pct"] = 8.0
    res_blue = decide(blue_over, [{"text": _memory_text("seed-blueharbor-drift"), "type": "world"}])
    assert res_blue["action"] == "escalate"
    assert res_blue["code"] == "PRICE-DRIFT"


def test_local_recall_covers_all_cases_and_prefers_latest_note(tmp_path):
    with Store(tmp_path / "desk.db") as store:
        store.seed_cases(OPEN_CASES)
        memory = LocalMemory(store)
        memory.seed()

        expected = {
            "brightpath-first": ("escalate", None),
            "apex-3": ("approve", "FUEL-OK"),
            "apex-6": ("request_credit_memo", "CM-FUEL"),
            "northwind-wrap": ("approve", "NW-WRAP"),
            "helios-dup": ("reject_duplicate", "HELIOS-R"),
            "meridian-terms": ("approve", "NET45-MERIDIAN"),
            "kaveri-trueup": ("route", "ENG-14"),
            "sable-callout": ("approve", "SABLE-WO"),
            "lumen-revision": ("request_document", "LUMEN-ADDENDUM"),
            "blueharbor-drift": ("approve", "PRICE-DRIFT"),
        }
        for case in store.list_cases():
            hits = memory.recall(recall_query(case), vendor=case["vendor"])
            decision = decide(case, hits, used_bank=True)
            assert (decision["action"], decision["code"]) == expected[case["id"]], case["id"]

        # Retaining multiple notes should surface the latest one first in _prior_case.
        memory.retain(
            content="Brightpath Catering invoice BP-1008. exception_type=unknown_vendor. Resolution: escalate. Analyst note: Old note.",
            context="analyst confirmed resolution",
            document_id="desk-bp-1",
            metadata={"vendor": "Brightpath Catering"},
        )
        memory.retain(
            content="Brightpath Catering invoice BP-1008-B. exception_type=unknown_vendor. Resolution: route. Analyst note: Newest note.",
            context="analyst confirmed resolution",
            document_id="desk-bp-2",
            metadata={"vendor": "Brightpath Catering"},
        )
        bp = _case("brightpath-first")
        bp["invoice_number"] = "BP-1008-C"
        bp_hits = memory.recall(recall_query(bp), vendor=bp["vendor"])
        bp_decision = decide(bp, bp_hits, used_bank=True)
        assert bp_decision["action"] == "route"
        assert "Newest note" in bp_decision["rationale"]

        # Retaining 5 experience notes on Apex must not crowd out the standing world policy.
        for idx in range(5):
            memory.retain(
                content=f"Apex Freight Lines invoice APL-44{idx}. exception_type=amount_over_po. Reason: Fuel surcharge line FSC-03 was added after the tender. Resolution: approve. Analyst note: Checked {idx}.",
                context="analyst confirmed resolution",
                document_id=f"desk-apex-{idx}",
                metadata={"vendor": "Apex Freight Lines"},
            )
        apex_hits = memory.recall(recall_query(_case("apex-3")), vendor="Apex Freight Lines")
        assert any("FUEL-OK" in item["text"] for item in apex_hits)


def test_http_reflect_intake_memories_reset_and_validation(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "desk.db"),
        backend="local",
        bank_id="secondpass-ap",
        base_url="https://api.hindsight.vectorize.io",
        api_key="",
    )
    app = create_app(settings)
    client = app.test_client()

    listed = client.get("/api/cases").get_json()
    assert listed["cases"][0]["id"] == "brightpath-first"
    assert listed["summary"] == {"total": 10, "open": 10, "resolved": 0}

    # Explain works locally and cites recalled policy or plain escalation.
    apex_explain = client.post("/api/cases/apex-3/review", json={"use_memory": True, "explain": True}).get_json()
    assert apex_explain["reflection"]
    assert "FUEL-OK" in apex_explain["reflection"]

    bp_explain = client.post("/api/cases/brightpath-first/review", json={"use_memory": True, "explain": True}).get_json()
    assert bp_explain["reflection"]
    assert "Escalate" in bp_explain["reflection"]
    assert bp_explain["recommendation"]["title"] == "Nothing recalled applies to this invoice"

    # Validation checks.
    assert client.get("/api/cases/missing-id").status_code == 404
    assert client.post("/api/cases/brightpath-first/similar").status_code == 400
    assert client.post("/api/cases/brightpath-first/resolve", json={"action": "approve", "note": ""}).status_code == 400
    assert client.post("/api/cases/brightpath-first/resolve", json={"action": "bogus", "note": "x"}).status_code == 400
    assert client.post("/api/cases", json={"vendor": ""}).status_code == 400

    # Create a custom case and verify standing policy applies.
    created = client.post(
        "/api/cases",
        json={
            "vendor": "Helios Components",
            "invoice_number": "HC-2240-R",
            "exception_type": "duplicate",
            "amount_cents": 312000,
            "po_amount_cents": 312000,
            "reship_ticket": "WH-884",
            "reason": "Reissue with warehouse reship ticket WH-884.",
        },
    )
    assert created.status_code == 201
    new_case = created.get_json()["case"]
    rev = client.post(f"/api/cases/{new_case['id']}/review", json={"use_memory": True}).get_json()
    assert rev["recommendation"]["action"] == "escalate"
    assert rev["recommendation"]["source"] == "standing_policy"

    # Memory listing & manual retain.
    mem_res = client.get("/api/memories")
    assert mem_res.status_code == 200
    assert len(mem_res.get_json()["memories"]) >= 8

    added_mem = client.post(
        "/api/memories",
        json={
            "vendor": "Kestrel Security",
            "exception_type": "unknown_vendor",
            "action": "route",
            "content": "Kestrel Security invoices under $2,000 route to Facilities.",
        },
    )
    assert added_mem.status_code == 201
    assert "Resolution: route" in added_mem.get_json()["memory"]["text"]
    queried = client.get("/api/memories?query=Kestrel%20Security").get_json()["memories"]
    assert any("Kestrel Security" in item["text"] for item in queried)

    # Clean follow-up suffixing (-B then -C) without -B-B chains.
    assert client.post("/api/cases/brightpath-first/resolve", json={"action": "escalate", "note": "Hold for vendor master."}).status_code == 200
    follow_b = client.post("/api/cases/brightpath-first/similar").get_json()["case"]
    assert follow_b["invoice_number"] == "BP-1008-B"
    assert client.post(f"/api/cases/{follow_b['id']}/resolve", json={"action": "escalate", "note": "Still waiting."}).status_code == 200
    follow_c = client.post(f"/api/cases/{follow_b['id']}/similar").get_json()["case"]
    assert follow_c["invoice_number"] == "BP-1008-C"

    # Reset restores baseline queue and local memories.
    assert client.post("/api/reset").status_code == 200
    after_reset = client.get("/api/cases").get_json()
    assert after_reset["summary"] == {"total": 10, "open": 10, "resolved": 0}
    assert len(client.get("/api/memories").get_json()["memories"]) == len(STANDING_RESOLUTIONS)

    # Recall exception returns JSON 502 instead of crashing.
    original_recall = app.config["MEMORY"].recall
    app.config["MEMORY"].recall = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        err_res = client.post("/api/cases/apex-3/review", json={"use_memory": True})
        assert err_res.status_code == 502
        assert "boom" in err_res.get_json()["error"]
    finally:
        app.config["MEMORY"].recall = original_recall
