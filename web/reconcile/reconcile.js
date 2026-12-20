let SNAP = null;

const FRIENDLY_ISSUE = {
  RCN_01_DROPPED_WEBHOOK: "Paid at gateway, portal timed out",
  RCN_02_PANIC_DUPLICATE: "Paid twice by mistake",
  RCN_03_SETTLEMENT_FEE_TAX_NET: "Bank deposit minus fee & GST",
  RCN_04_PRIOR_REFUND_OFFSET: "Prior refund deducted from payout",
  RCN_05_TRUNCATED_NAR_MATCH: "Shortened UTR in bank statement",
  RCN_06_MDR_CONTRACT_BREACH: "Gateway charged extra fee",
  RCN_07_ORPHAN_ISSUER_DEBIT: "Payer claims debit, no gateway record",
  RCN_08_LATE_REVERSAL_COLLISION: "Captured then reversed by bank",
};

function saveLocalState(data) {
  try { localStorage.setItem("ph_last_snap", JSON.stringify(data)); } catch (e) {}
}

function getLocalState() {
  try { return JSON.parse(localStorage.getItem("ph_last_snap") || "null"); } catch (e) { return null; }
}

async function loadPage() {
  // Automatically purge any leftover fake QUE000... demo rows from local cache
  try {
    const rawCustom = JSON.parse(localStorage.getItem("ph_custom_rows") || "[]");
    const cleanCustom = rawCustom.filter((r) => !/^QUE\d{5}$/.test(String(r.case_id || "")));
    if (cleanCustom.length !== rawCustom.length) {
      localStorage.setItem("ph_custom_rows", JSON.stringify(cleanCustom));
    }
  } catch (e) {}

  // Auto-pull live Razorpay Test Mode payments (e.g. UEMAQywGDLSQNy) on refresh
  await api("/api/razorpay/sync");

  const { status, data } = await api("/api/v1/controller/snapshot");
  if (status !== 200) return;

  // Strip any lingering QUE000... rows and merge user-added custom rows if server cold-started empty
  data.queue_preview = (data.queue_preview || []).filter((r) => !/^QUE\d{5}$/.test(String(r.case_id || "")));
  const custom = JSON.parse(localStorage.getItem("ph_custom_rows") || "[]");
  if (data.queue_preview.length === 0 && custom.length > 0) {
    data.queue_preview = custom;
    data.total_queue_cases = custom.length;
  }
  SNAP = data;
  saveLocalState(data);
  paint(data);
}

function paint(data) {
  $("k-cleared").textContent = (data.cash_position && data.cash_position.cleared_inr_fmt) || "₹0.00";
  $("k-refunded").textContent = (data.cash_position && data.cash_position.refunded_duplicates_inr_fmt) || "₹0.00";
  $("k-review").textContent = data.pending_exceptions_count || 0;
  $("k-speed").textContent = (data.last_batch && data.last_batch.throughput_per_sec) ? data.last_batch.throughput_per_sec + " / sec" : "—";
  renderTable();
}

function renderTable() {
  if (!SNAP) return;
  const q = ($("q-search").value || "").toLowerCase();
  const rows = (SNAP.queue_preview || []).filter((r) =>
    !q || r.case_id.toLowerCase().includes(q) || (r.rail || "").toLowerCase().includes(q) || (r.rrn_utr || "").includes(q)
  );
  if (!rows.length) {
    $("queue-table").innerHTML = `<div class="empty">No payments loaded. Add your college payments in <a href="/profile">Profile</a>.</div>`;
    return;
  }
  $("queue-table").innerHTML = `
    <table>
      <thead><tr><th>ID</th><th>Date</th><th>Time</th><th>Gateway</th><th>Issue</th><th>Amount</th><th>UTR / Ref</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>${rows.map((r) => `
        <tr>
          <td class="mono"><b>${esc(r.case_id)}</b></td>
          <td class="mono">${esc(r.received_date || "—")}</td>
          <td class="mono">${esc(r.received_time || "—")}</td>
          <td><span class="tag t-info">${esc(r.rail)}</span></td>
          <td>${esc(FRIENDLY_ISSUE[r.discrepancy_code] || r.discrepancy_code)}</td>
          <td class="mono"><b>${esc(r.amount_fmt)}</b></td>
          <td class="mono">${esc(r.rrn_utr)}</td>
          <td>${r.closed_or_inflight ? `<span class="tag t-ok">Done</span>` : `<span class="tag t-warn">Pending</span>`}</td>
          <td>${r.closed_or_inflight ? "—" : `<button class="btn btn-sm" onclick="checkOne('${esc(r.case_id)}')">Check One</button>`}</td>
        </tr>`).join("")}
      </tbody>
    </table>
  `;
}

async function runDailyCheck() {
  const btn = $("run-btn");
  btn.disabled = true;
  btn.textContent = "Checking...";
  try {
    const custom = JSON.parse(localStorage.getItem("ph_custom_rows") || "[]");
    if (custom.length) {
      await api("/api/v1/controller/reset", {});
      await api("/api/v1/controller/ingest", { records: custom });
    }
    const { status, data } = await api("/api/v1/controller/batch-close", { limit: custom.length || 1 });
    if (status >= 400) { toast(data.message || "Could not run check.", "bad"); return; }
    const msg = `Checked ${data.total_cases} payment(s): ${data.auto_closed} fixed, ${data.step_up_exceptions} need review.`;
    toast(msg, "ok");
    pushNotification(msg);
    await loadPage();
  } finally {
    btn.disabled = false;
    btn.textContent = "Run Daily Check";
  }
}

async function checkOne(caseId) {
  let { status, data } = await api("/api/v1/controller/evaluate-case", { case_id: caseId });
  if (status >= 400) {
    // Auto-sync custom row to Lambda memory/tmp after a cold start, then retry once
    const row = (SNAP && SNAP.queue_preview || []).find((r) => r.case_id === caseId);
    if (row) {
      await api("/api/v1/controller/ingest", { records: [row] });
      const retry = await api("/api/v1/controller/evaluate-case", { case_id: caseId });
      status = retry.status;
      data = retry.data;
    }
  }
  if (status >= 400) { toast(data.message || data.error || "Error checking payment.", "bad"); return; }
  toast(`${caseId}: ${data.verdict === "ALLOW" ? "Fixed automatically" : (data.verdict === "STEP_UP" ? "Sent to Review" : "Skipped")}`, "info");
  await loadPage();
}

async function clearDefaultData() {
  await api("/api/v1/controller/reset", {});
  localStorage.removeItem("ph_custom_rows");
  localStorage.removeItem("ph_last_snap");
  toast("Queue cleared.", "ok");
  await loadPage();
}

renderTopbar("reconcile");
loadPage();
