const state = {
  cases: [],
  health: null,
  selectedId: null,
  filter: "all",
  useMemory: true,
  review: null,
  reviewError: "",
  retainedByCase: {},
  busy: false,
};

const queueEl = document.querySelector("#queue");
const filtersEl = document.querySelector("#queue-filters");
const workspaceEl = document.querySelector("#workspace");
const memoryEl = document.querySelector("#memory");
const pillEl = document.querySelector("#backend-pill");
const countEl = document.querySelector("#queue-count");

const intakeModal = document.querySelector("#intake-modal");
const intakeForm = document.querySelector("#intake-form");
const intakeError = document.querySelector("#intake-error");
const bankModal = document.querySelector("#bank-modal");
const bankList = document.querySelector("#bank-list");
const bankSummary = document.querySelector("#bank-summary");
const bankSearch = document.querySelector("#bank-search");
const bankRetainForm = document.querySelector("#bank-retain-form");

const PRESETS = {
  "apex-over": {
    vendor: "Apex Freight Lines",
    invoice_number: "APL-4510",
    exception_type: "amount_over_po",
    amount_dollars: "10500.00",
    po_amount_dollars: "10000.00",
    delta_pct: "5.0",
    reason: "Fuel surcharge line FSC-09 is 5.0 percent above the purchase order.",
    evidence: "PO-4501 was issued for $10,000.00.\nFuel surcharge added $500.00 (5.0%).",
  },
  "helios-ticket": {
    vendor: "Helios Components",
    invoice_number: "HC-2240-R",
    exception_type: "duplicate",
    amount_dollars: "3120.00",
    po_amount_dollars: "3120.00",
    reship_ticket: "WH-884",
    reason: "Reissue invoice ending in -R with warehouse reship ticket WH-884 attached.",
    evidence: "Original invoice HC-2240 failed delivery.\nWarehouse reship ticket WH-884 is attached.",
  },
  "sable-high": {
    vendor: "Sable Facilities",
    invoice_number: "SF-945",
    exception_type: "after_hours",
    amount_dollars: "950.00",
    po_amount_dollars: "",
    work_order: "WO-1910",
    reason: "After-hours emergency chiller callout with work order WO-1910.",
    evidence: "Work order WO-1910 signed on site.\nCallout total is $950.00.",
  },
  "new-vendor": {
    vendor: "Kestrel Security",
    invoice_number: "KS-104",
    exception_type: "unknown_vendor",
    amount_dollars: "1450.00",
    po_amount_dollars: "",
    reason: "First invoice from Kestrel Security. No vendor master record or PO on file.",
    evidence: "Vendor master has no Kestrel Security record.\nNo PO printed on invoice.",
  },
};

document.querySelector("#reset").addEventListener("click", async () => {
  if (!window.confirm("Reset the queue and, on the local stand-in, the retained notes?")) return;
  const response = await fetch("/api/reset", { method: "POST" });
  if (!response.ok) return;
  state.selectedId = null;
  state.review = null;
  state.reviewError = "";
  state.retainedByCase = {};
  await load();
  render();
});

document.querySelector("#open-intake").addEventListener("click", () => {
  intakeForm.reset();
  intakeForm.elements.invoice_date.value = new Date().toISOString().slice(0, 10);
  intakeError.hidden = true;
  intakeModal.showModal();
});

document.querySelector("#close-intake").addEventListener("click", () => intakeModal.close());
document.querySelector("#cancel-intake").addEventListener("click", () => intakeModal.close());

document.querySelectorAll("[data-preset]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const preset = PRESETS[btn.dataset.preset];
    if (!preset) return;
    intakeForm.reset();
    intakeForm.elements.invoice_date.value = new Date().toISOString().slice(0, 10);
    Object.entries(preset).forEach(([key, val]) => {
      if (intakeForm.elements[key]) intakeForm.elements[key].value = val;
    });
    intakeError.hidden = true;
  });
});

intakeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  intakeError.hidden = true;
  const fd = new FormData(intakeForm);
  const toCents = (raw) => {
    const trimmed = String(raw || "").trim();
    if (!trimmed) return null;
    return Math.round(Number(trimmed) * 100);
  };
  const payload = {
    vendor: fd.get("vendor"),
    invoice_number: fd.get("invoice_number"),
    exception_type: fd.get("exception_type"),
    invoice_date: fd.get("invoice_date"),
    amount_cents: toCents(fd.get("amount_dollars")),
    po_amount_cents: toCents(fd.get("po_amount_dollars")),
    reason: fd.get("reason"),
    delta_pct: fd.get("delta_pct"),
    work_order: fd.get("work_order"),
    reship_ticket: fd.get("reship_ticket"),
    sku: fd.get("sku"),
    days_outstanding: fd.get("days_outstanding"),
    line_amount_cents: toCents(fd.get("line_amount_dollars")),
    revisions_billed: fd.get("revisions_billed"),
    revisions_covered: fd.get("revisions_covered"),
    evidence: fd.get("evidence"),
  };
  const response = await fetch("/api/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await response.json();
  if (!response.ok) {
    intakeError.textContent = body.error || "Could not create exception.";
    intakeError.hidden = false;
    return;
  }
  intakeModal.close();
  await load();
  await select(body.case.id);
});

document.querySelector("#open-bank").addEventListener("click", async () => {
  bankSearch.value = "";
  await loadBank();
  bankModal.showModal();
});
document.querySelector("#close-bank").addEventListener("click", () => bankModal.close());
[intakeModal, bankModal].forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
});
document.querySelector("#bank-recall-btn").addEventListener("click", () => loadBank(bankSearch.value));
document.querySelector("#bank-all-btn").addEventListener("click", () => {
  bankSearch.value = "";
  loadBank();
});

bankRetainForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fd = new FormData(bankRetainForm);
  const response = await fetch("/api/memories", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      vendor: fd.get("vendor"),
      exception_type: fd.get("exception_type"),
      action: fd.get("action"),
      content: fd.get("content"),
      type: fd.get("action") ? "experience" : "world",
    }),
  });
  if (!response.ok) {
    const err = await response.json();
    window.alert(err.error || "Could not retain memory.");
    return;
  }
  bankRetainForm.reset();
  await loadBank(bankSearch.value);
  if (state.selectedId) await runReview();
});

async function loadBank(query = "") {
  const url = query.trim()
    ? `/api/memories?query=${encodeURIComponent(query.trim())}`
    : "/api/memories";
  const response = await fetch(url);
  const body = await response.json();
  const memories = body.memories || [];
  const worldCount = memories.filter((m) => m.type === "world").length;
  const expCount = memories.length - worldCount;
  bankSummary.textContent = query.trim()
    ? `${memories.length} recalled match${memories.length === 1 ? "" : "es"} for ${JSON.stringify(query.trim())}`
    : `${memories.length} memories in ${body.backend.label} (${worldCount} standing policies, ${expCount} desk notes)`;
  bankList.replaceChildren();
  if (!memories.length) {
    bankList.append(h("p", "quiet-dark", "No matching memories found."));
    return;
  }
  memories.forEach((item) => {
    const card = h("div", "bank-item");
    const meta = h("div", "bank-item-meta");
    meta.append(
      h("span", `badge ${item.type === "world" ? "world" : "experience"}`, item.type || "memory"),
      document.createTextNode(item.document_id || ""),
    );
    card.append(meta, h("p", "", item.text));
    bankList.append(card);
  });
}

async function load() {
  const [healthRes, casesRes] = await Promise.all([
    fetch("/api/health"),
    fetch("/api/cases"),
  ]);
  const health = await healthRes.json();
  const cases = await casesRes.json();
  state.health = health;
  state.cases = cases.cases || [];
  pillEl.textContent = health.backend === "hindsight"
    ? `Hindsight · ${health.bank_id}`
    : "Local recall stand-in";
  pillEl.className = health.backend === "hindsight" ? "pill live" : "pill warn";
  if (health.warning) pillEl.title = health.warning;
}

function money(cents) {
  if (cents === null || cents === undefined) return "—";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
}

function h(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFilters() {
  const openCount = state.cases.filter((c) => c.status === "open").length;
  const closedCount = state.cases.length - openCount;
  filtersEl.replaceChildren();
  [
    ["all", `All (${state.cases.length})`],
    ["open", `Open (${openCount})`],
    ["resolved", `Closed (${closedCount})`],
  ].forEach(([key, label]) => {
    const btn = h("button", `filter-tab${state.filter === key ? " active" : ""}`, label);
    btn.type = "button";
    btn.addEventListener("click", () => {
      state.filter = key;
      render();
    });
    filtersEl.append(btn);
  });
}

function render() {
  const openCount = state.cases.filter((item) => item.status === "open").length;
  countEl.textContent = `${openCount} open`;
  renderFilters();
  queueEl.replaceChildren();
  const visible = state.cases.filter((item) => {
    if (state.filter === "open") return item.status === "open";
    if (state.filter === "resolved") return item.status === "resolved";
    return true;
  });
  visible.forEach((item) => {
    const button = h(
      "button",
      `queue-item${item.id === state.selectedId ? " active" : ""}${item.status === "resolved" ? " resolved" : ""}`,
    );
    button.append(
      h("strong", "", item.vendor),
      h("small", "", `${item.invoice_number} · ${money(item.amount_cents)}`),
    );
    const hint = h(
      "span",
      "hint",
      item.status === "resolved" ? `Closed · ${item.resolution_action}` : item.queue_hint,
    );
    button.append(hint);
    button.addEventListener("click", () => select(item.id));
    queueEl.append(button);
  });

  const selected = state.cases.find((item) => item.id === state.selectedId);
  if (!selected) {
    workspaceEl.replaceChildren();
    const section = h("section", "empty");
    section.append(
      h("p", "eyebrow", "Start here"),
      h("h2", "", "Three invoices tell the whole story."),
    );
    const ol = document.createElement("ol");
    const stories = [
      ["brightpath-first", "Brightpath Catering", "with memory on. There is nothing to recall, so the desk escalates."],
      ["apex-3", "Apex APL-4419", ". Turn memory off, then on. The same three percent surcharge changes from an escalation into FUEL-OK."],
      ["apex-6", "Apex APL-4488", ". It is the same standing resolution, and the action is a credit memo, not a payment."],
    ];
    stories.forEach(([id, label, rest]) => {
      const li = document.createElement("li");
      li.append(document.createTextNode("Open "));
      const btn = h("button", "story-link", label);
      btn.type = "button";
      btn.addEventListener("click", () => select(id));
      li.append(btn, document.createTextNode(` ${rest}`));
      ol.append(li);
    });
    section.append(ol);
    workspaceEl.append(section);
    memoryEl.replaceChildren(h("p", "quiet", "Recall has not run. The right-hand side stays empty until you ask."));
    return;
  }
  renderCase(selected);
}

async function select(id) {
  state.selectedId = id;
  state.review = null;
  state.reviewError = "";
  render();
  await runReview();
}

async function runReview(explain = false) {
  state.busy = true;
  state.reviewError = "";
  render();
  try {
    const response = await fetch(`/api/cases/${state.selectedId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ use_memory: state.useMemory, explain }),
    });
    const body = await response.json();
    if (!response.ok) {
      state.reviewError = body.error || "Could not review exception.";
      state.review = null;
    } else {
      state.review = body;
    }
  } catch (err) {
    state.reviewError = err.message || "Network error while reviewing exception.";
  } finally {
    state.busy = false;
    render();
  }
}

function caseFactEntries(item) {
  const rows = [
    ["Invoice", item.invoice_number],
    ["Date", item.invoice_date],
    ["Purchase order", money(item.po_amount_cents)],
    ["Variance", item.delta_pct == null ? "—" : `${item.delta_pct}%`],
    ["Status", item.status],
  ];
  if (item.work_order) rows.push(["Work order", item.work_order]);
  if (item.sku) rows.push(["SKU", item.sku]);
  if (item.reship_ticket) rows.push(["Reship ticket", item.reship_ticket]);
  if (item.days_outstanding != null) rows.push(["Days outstanding", `${item.days_outstanding} days`]);
  if (item.line_amount_cents != null) rows.push(["Line amount", money(item.line_amount_cents)]);
  if (item.revisions_billed != null) {
    rows.push(["Revisions", `${item.revisions_billed} billed / ${item.revisions_covered ?? 0} covered`]);
  }
  return rows;
}

function renderCase(item) {
  const review = state.review;
  workspaceEl.replaceChildren();
  const head = h("div", "case-head");
  const titles = h("div");
  titles.append(h("p", "eyebrow", item.exception_type.replaceAll("_", " ")), h("h2", "", item.vendor));
  head.append(titles, h("div", "money", money(item.amount_cents)));
  workspaceEl.append(head, h("p", "reason", item.reason));

  const facts = h("div", "facts");
  caseFactEntries(item).forEach(([label, value]) => {
    const fact = h("div", "fact");
    fact.append(h("span", "", label), document.createTextNode(String(value)));
    facts.append(fact);
  });
  workspaceEl.append(facts);

  const evidence = h("ul", "evidence");
  item.evidence.forEach((line) => evidence.append(h("li", "", line)));
  workspaceEl.append(evidence);

  if (item.status === "resolved") {
    const summary = h("section", "resolved-summary");
    const actionLabel = (review && review.actions && review.actions[item.resolution_action]) || item.resolution_action;
    summary.append(
      h("p", "kicker", `Closed resolution · ${item.resolution_source || "analyst"}`),
      h("h3", "", actionLabel),
      h("p", "", item.resolution_note || ""),
    );
    workspaceEl.append(summary);
  }

  const toggle = h("div", "toggle");
  [["on", "With memory"], ["off", "Without memory"]].forEach(([value, label]) => {
    const button = h("button", (state.useMemory ? "on" : "off") === value ? "selected" : "", label);
    button.type = "button";
    button.addEventListener("click", async () => {
      state.useMemory = value === "on";
      await runReview();
    });
    toggle.append(button);
  });
  workspaceEl.append(toggle);

  if (state.reviewError) {
    workspaceEl.append(h("p", "inline-error", state.reviewError));
  }

  if (state.busy || !review) {
    if (state.busy) workspaceEl.append(h("p", "", "Recalling…"));
    return;
  }

  const rec = review.recommendation;
  const verdict = h("section", `verdict ${rec.action}`);
  const kickerText = !state.useMemory
    ? "Memory off · recall skipped"
    : rec.source === "standing_policy"
      ? "Standing resolution"
      : rec.source === "prior_case"
        ? "Retained by this desk · still needs a confirmation"
        : "Recall ran · no applicable resolution";
  verdict.append(
    h("p", "kicker", kickerText),
    h("h3", "", rec.title),
    h("p", "", rec.rationale),
    h("p", "", `${rec.action_label}${rec.code ? ` · ${rec.code}` : ""}`),
  );
  if (rec.checklist && rec.checklist.length) {
    const list = h("ul", "checklist");
    rec.checklist.forEach((line) => list.append(h("li", "", line)));
    verdict.append(list);
  }
  workspaceEl.append(verdict);

  const bank = review.backend.bank_id || "local-stand-in";
  const call = state.useMemory
    ? `client.recall(\n  bank_id="${bank}",\n  query=${JSON.stringify(review.query)},\n  budget="mid",\n)\n→ ${review.memories.length} memor${review.memories.length === 1 ? "y" : "ies"} · ${review.elapsed_ms} ms\n${rec.because}`
    : `recall skipped\nWithout a recalled resolution the only action is escalate.\n${rec.because}`;
  workspaceEl.append(h("pre", "call", call));

  if (rec.reflect_error) {
    workspaceEl.append(h("p", "inline-error", `Note drafting error: ${rec.reflect_error}`));
  }

  let noteField = null;
  if (review.reflection) {
    const box = h("div", "note-box");
    const boxHead = h("div", "note-box-head");
    const label = review.backend.backend === "hindsight"
      ? "Hindsight reflect"
      : "Drafted file note (local stand-in)";
    boxHead.append(h("p", "kicker", label));
    if (item.status === "open") {
      const useBtn = h("button", "chip", "Use in note");
      useBtn.type = "button";
      useBtn.addEventListener("click", () => {
        if (noteField) {
          noteField.value = review.reflection;
          noteField.focus();
        }
      });
      boxHead.append(useBtn);
    }
    box.append(boxHead, h("p", "", review.reflection));
    workspaceEl.append(box);
  }

  if (item.status === "open") {
    const form = h("form", "composer");
    const selectInput = document.createElement("select");
    selectInput.name = "action";
    Object.entries(review.actions).forEach(([action, label]) => {
      const option = document.createElement("option");
      option.value = action;
      option.textContent = label;
      if (action === rec.action) option.selected = true;
      selectInput.append(option);
    });
    const note = document.createElement("textarea");
    note.name = "note";
    note.required = true;
    note.value = review.reflection
      ? review.reflection
      : rec.code
        ? `${rec.rationale} Code ${rec.code}.`
        : rec.rationale;
    noteField = note;
    const row = h("div", "row");
    const submit = h("button", "primary", "Confirm and retain");
    submit.type = "submit";
    const explainLabel = review.backend.backend === "hindsight"
      ? "Ask Hindsight to write the note"
      : "Draft grounded note";
    const explain = h("button", "secondary", explainLabel);
    explain.type = "button";
    explain.disabled = !state.useMemory;
    if (!state.useMemory) explain.title = "Turn memory on to draft from recalled resolutions.";
    explain.addEventListener("click", () => runReview(true));
    row.append(submit, explain);
    const formError = h("p", "inline-error");
    formError.hidden = true;
    form.append(selectInput, note, formError, row);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      formError.hidden = true;
      submit.disabled = true;
      try {
        const response = await fetch(`/api/cases/${item.id}/resolve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: selectInput.value,
            note: note.value,
            recommended_action: rec.action,
            source: rec.source,
          }),
        });
        const body = await response.json();
        if (!response.ok) {
          formError.textContent = body.error || "Could not retain the resolution.";
          formError.hidden = false;
          submit.disabled = false;
          return;
        }
        state.retainedByCase[item.id] = body.retained;
        await load();
        render();
      } catch (err) {
        formError.textContent = err.message || "Network error while retaining resolution.";
        formError.hidden = false;
        submit.disabled = false;
      }
    });
    workspaceEl.append(form);
  } else {
    const similarWrap = h("div", "similar-panel");
    const row = h("div", "row");
    const again = h("button", "secondary", "File a similar invoice");
    again.type = "button";
    again.addEventListener("click", async () => {
      const response = await fetch(`/api/cases/${item.id}/similar`, { method: "POST" });
      const body = await response.json();
      if (!response.ok) {
        window.alert(body.error || "Could not file a follow-up.");
        return;
      }
      await load();
      await select(body.case.id);
    });
    row.append(again);
    similarWrap.append(row);
    workspaceEl.append(similarWrap);
  }

  memoryEl.replaceChildren();
  if (!state.useMemory) {
    memoryEl.append(h("p", "quiet", "Memory is off for this pass. Nothing was recalled, on purpose."));
    return;
  }
  if (!review.memories.length) {
    memoryEl.append(h("p", "quiet", "Recall ran. Nothing in the bank applied to this vendor."));
  }
  review.memories.forEach((itemMemory) => {
    const card = h("article", "memory-card");
    card.append(h("div", "type", itemMemory.type || "memory"), h("p", "", itemMemory.text));
    memoryEl.append(card);
  });
  const justRetained = state.retainedByCase[item.id];
  if (justRetained) {
    const card = h("article", "memory-card");
    card.append(h("div", "type", "just retained"), h("p", "", justRetained.content));
    memoryEl.append(card);
  }
  if (review.backend.warning) memoryEl.append(h("p", "warn-line", review.backend.warning));
}

load()
  .then(render)
  .catch(() => {
    pillEl.textContent = "Desk unavailable";
    pillEl.className = "pill warn";
  });
