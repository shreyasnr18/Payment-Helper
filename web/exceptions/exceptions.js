const FRIENDLY_REASON = {
  RCN_01_DROPPED_WEBHOOK: "Payment captured at gateway, but confirmation did not reach college bank account.",
  RCN_02_PANIC_DUPLICATE: "Duplicate payment detected; bank settlement or refund confirmation pending.",
  RCN_03_SETTLEMENT_FEE_TAX_NET: "Settled amount differs from expected fee after gateway charges/GST.",
  RCN_07_ORPHAN_ISSUER_DEBIT: "Payer debit reported, but payment has not arrived in college bank account.",
  EVIDENCE_MISSING: "Bank settlement proof has not reached the college account yet.",
  HIGH_VALUE_STEP_UP: "High-value payment awaiting final bank credit confirmation.",
};

let _REVIEW_ROWS = [];

async function loadExceptions() {
  const { status, data } = await api("/api/v1/controller/snapshot");
  if (status !== 200) return;

  const queue = data.queue_preview || [];
  const exceptions = data.stepup_exceptions || [];
  const ledger = data.ledger_entries || [];

  // Map latest ledger outcome by case_id
  const settledSet = new Set();
  for (const e of ledger) {
    if (e.verdict === "ALLOW" || e.settlement_status === "SETTLED" || e.settlement_status === "AUTO_CLOSED") {
      settledSet.add(e.case_id);
    }
  }
  const excByCase = {};
  for (const ex of exceptions) {
    excByCase[ex.case_id] = ex;
  }

  // Merge queue + exceptions into one clean bank-receipt status list
  const seen = new Set();
  const rows = [];
  for (const q of queue) {
    seen.add(q.case_id);
    const ex = excByCase[q.case_id];
    const reached = Boolean(settledSet.has(q.case_id) && (!ex || ex.status === "APPROVED_SETTLED"));
    const reasonCode = (ex && ex.block_reason) || q.discrepancy_code || "EVIDENCE_MISSING";
    rows.push({
      case_id: q.case_id,
      payer_id: q.payer_id || "—",
      rail: q.rail || "RAZORPAY",
      amount_minor: q.amount_minor || 0,
      amount_fmt: q.amount_fmt || "₹0.00",
      amount_plain: q.amount_minor ? (Number(q.amount_minor) / 100).toFixed(2) : "",
      rrn_utr: q.rrn_utr || "",
      received_date: q.received_date || "",
      received_time: q.received_time || "",
      reached,
      reason: reached
        ? "Payment verified and credited to the college bank account."
        : (FRIENDLY_REASON[reasonCode] || `Did not reach college bank account (${reasonCode}).`),
    });
  }
  for (const ex of exceptions) {
    if (seen.has(ex.case_id)) continue;
    const reached = ex.status === "APPROVED_SETTLED";
    const reasonCode = ex.block_reason || "EVIDENCE_MISSING";
    rows.push({
      case_id: ex.case_id,
      payer_id: ex.payer_id || ex.case_id,
      rail: ex.rail || "RAZORPAY",
      amount_minor: ex.amount_minor || 0,
      amount_fmt: ex.amount_fmt || "₹0.00",
      amount_plain: ex.amount_minor ? (Number(ex.amount_minor) / 100).toFixed(2) : "",
      rrn_utr: ex.rrn_utr || ex.case_id,
      received_date: "",
      received_time: "",
      reached,
      reason: reached
        ? "Payment verified and credited to the college bank account."
        : (FRIENDLY_REASON[reasonCode] || `Did not reach college bank account (${reasonCode}).`),
    });
  }

  _REVIEW_ROWS = rows;
  if (!rows.length) {
    $("exc-list").innerHTML = `<div class="empty">No payments to review yet. Add a payment in <a href="/profile">Profile</a> or run <a href="/reconcile">Check</a>.</div>`;
    return;
  }

  $("exc-list").innerHTML = rows.map((r, idx) => `
    <div class="card">
      <div class="card-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <b class="mono">${esc(r.case_id)}</b>
          <span class="tag t-info">${esc(r.rail)}</span>
          <b class="mono">${esc(r.amount_fmt)}</b>
          ${r.received_date ? `<span class="muted mono" style="font-size:11.5px;">${esc(r.received_date)} ${esc(r.received_time)}</span>` : ""}
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          ${r.reached
            ? `<span class="tag t-ok">Reached Bank Account</span>`
            : `<span class="tag t-bad">Not Reached Bank Account</span>
               <button class="btn btn-dark btn-sm" onclick="forwardToBank(${idx})" title="Forward issue to Bank tab">Forward &rarr;</button>`}
        </div>
      </div>
      <div class="card-body" style="padding:12px 18px;font-size:13.5px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
        <div>
          <span class="${r.reached ? "muted" : ""}">${esc(r.reason)}</span>
        </div>
        ${r.rrn_utr ? `<span class="mono muted" style="font-size:12px;">UTR/Ref: ${esc(r.rrn_utr)}</span>` : ""}
      </div>
    </div>
  `).join("");
}

function forwardToBank(idx) {
  const row = _REVIEW_ROWS[idx];
  if (!row) return;
  localStorage.setItem("ph_bank_forward", JSON.stringify(row));
  location.href = "/bank";
}

renderTopbar("exceptions");
loadExceptions();
