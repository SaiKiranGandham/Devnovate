"""Print the before/after the desk is built around.

    python -m secondpass.cli
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from secondpass.agent import decide, recall_query, resolution_memory
from secondpass.cases import OPEN_CASES
from secondpass.memory import LocalMemory
from secondpass.store import Store


def main() -> None:
    with TemporaryDirectory() as tmp:
        with Store(Path(tmp) / "desk.db") as store:
            store.seed_cases(OPEN_CASES)
            memory = LocalMemory(store)
            memory.seed()
            _show(store, memory, "brightpath-first", use_memory=True)
            _show(store, memory, "apex-3", use_memory=False)
            _show(store, memory, "apex-3", use_memory=True)
            _show(store, memory, "apex-6", use_memory=True)

            case = store.get_case("brightpath-first")
            assert case is not None
            note = (
                "Hold Brightpath Catering invoices until procurement creates the vendor "
                "master record. Do not pay from the PDF alone."
            )
            content = resolution_memory(case, "escalate", note, "escalate")
            print("\nRETAIN desk-brightpath-first")
            print(content)
            memory.retain(
                content=content,
                context="analyst confirmed resolution",
                document_id="desk-brightpath-first",
                metadata={"vendor": case["vendor"], "action": "escalate"},
            )
            follow = dict(case)
            follow["id"] = "brightpath-second"
            follow["invoice_number"] = "BP-1008-B"
            _print_review(
                "brightpath follow-up",
                follow,
                memory.recall(recall_query(follow), vendor=follow["vendor"]),
                True,
            )


def _show(store: Store, memory: LocalMemory, case_id: str, use_memory: bool) -> None:
    case = store.get_case(case_id)
    assert case is not None
    memories = memory.recall(recall_query(case), vendor=case["vendor"]) if use_memory else []
    _print_review(case_id, case, memories, use_memory)


def _print_review(label: str, case: dict, memories: list[dict], use_memory: bool) -> None:
    decision = decide(case, memories if use_memory else [], used_bank=use_memory)
    print("\n" + "=" * 72)
    print(f"{label}  |  memory={'on' if use_memory else 'off'}")
    print("RECALL", recall_query(case))
    print(f"hits={len(memories)}  action={decision['action']}  code={decision['code']}")
    print(decision["title"])
    print(decision["rationale"])


if __name__ == "__main__":
    main()
