function saveLetterhead() {
  localStorage.setItem("ph_lh_header", $("lh-head").value.trim());
  localStorage.setItem("ph_lh_footer", $("lh-foot").value.trim());
  localStorage.setItem("ph_erp_url", $("erp-url").value.trim());
  toast("College letterhead & ERP settings saved!", "ok");
}

function downloadFile(name, content, type) {
  const blob = new Blob([content], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  toast(`Downloaded ${name}`, "ok");
}

async function getLiveRows() {
  const { status, data } = await api("/api/v1/controller/snapshot");
  if (status !== 200) return [];
  return data.queue_preview || [];
}

async function exportExcel() {
  const rows = await getLiveRows();
  const csv = ["case_id,student_id,rail,amount,utr,issue,status"]
    .concat(rows.map((r) => `${r.case_id},${r.payer_id},${r.rail},${r.amount_minor / 100},${r.rrn_utr},${r.discrepancy_code},${r.closed_or_inflight ? "DONE" : "PENDING"}`))
    .join("\n");
  downloadFile("payment_report.csv", csv, "text/csv");
}

async function exportWord() {
  const rows = await getLiveRows();
  const h = localStorage.getItem("ph_lh_header") || "College Payment Report";
  const html = `<html><body><h2 style="text-align:center;">${esc(h)}</h2><table border="1" cellpadding="6" cellspacing="0" width="100%"><tr><th>ID</th><th>Student</th><th>Rail</th><th>Amount</th><th>UTR</th><th>Status</th></tr>` +
    rows.map((r) => `<tr><td>${esc(r.case_id)}</td><td>${esc(r.payer_id)}</td><td>${esc(r.rail)}</td><td>${esc(r.amount_fmt)}</td><td>${esc(r.rrn_utr)}</td><td>${r.closed_or_inflight ? "DONE" : "PENDING"}</td></tr>`).join("") +
    `</table></body></html>`;
  downloadFile("payment_report.doc", html, "application/msword");
}

async function exportMySQL() {
  const rows = await getLiveRows();
  const sql = ["CREATE TABLE IF NOT EXISTS payment_recon (case_id VARCHAR(64), student_id VARCHAR(64), rail VARCHAR(32), amount_minor INT, utr VARCHAR(32), status VARCHAR(16));"]
    .concat(rows.map((r) => `INSERT INTO payment_recon VALUES ('${r.case_id}','${r.payer_id}','${r.rail}',${r.amount_minor},'${r.rrn_utr}','${r.closed_or_inflight ? "DONE" : "PENDING"}');`))
    .join("\n");
  downloadFile("payment_report.sql", sql, "text/plain");
}

async function exportPowerBI() {
  const rows = await getLiveRows();
  downloadFile("payment_report_powerbi.json", JSON.stringify(rows, null, 2), "application/json");
}

$("lh-head").value = localStorage.getItem("ph_lh_header") || "";
$("lh-foot").value = localStorage.getItem("ph_lh_footer") || "";
$("erp-url").value = localStorage.getItem("ph_erp_url") || "";
renderTopbar("export");

let _LAST_METRICS = null;
const _fmtPct = (v) => (v === null || v === undefined ? "— (run test)" : `${v}%`);
const _fmtMs = (lat) => (!lat || !lat.count ? "— (0 calls)" : `${lat.avg_ms} ms avg  (p95: ${lat.p95_ms} ms, n=${lat.count})`);

async function loadLiveMetrics() {
  const box = $("live-metrics-box");
  if (!box) return;
  const { status, data } = await api("/api/metrics/live");
  if (status !== 200 || !data) {
    box.innerHTML = `<div class="empty">Could not load live metrics.</div>`;
    return;
  }
  _LAST_METRICS = data;
  const aws = data.aws_runtime || {};
  const cam = data.camera_agent || {};
  const gt = cam.ground_truth_field_metrics || {};
  const voc = data.voice_agent || {};
  const pay = data.payment_engine || {};
  const ml = pay.ml_holdout_800_unseen || {};

  box.innerHTML = `
    <div class="grid-2" style="gap:16px;">
      <div style="border:1px solid var(--line);padding:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <b>1. AWS Lambda Runtime (${esc(aws.region || "us-east-1")})</b>
          <span class="tag t-info">${aws.total_api_calls || 0} API calls</span>
        </div>
        <table>
          <tr><td class="muted">HTTP 2xx Availability</td><td class="mono"><b>${_fmtPct(aws.availability_pct)}</b> (${aws.http_2xx || 0} ok / ${aws.http_errors || 0} err)</td></tr>
          <tr><td class="muted">Response Latency</td><td class="mono">${_fmtMs(aws.latency)}</td></tr>
          <tr><td class="muted">Min / Max Latency</td><td class="mono">${aws.latency && aws.latency.count ? `${aws.latency.min_ms} ms / ${aws.latency.max_ms} ms` : "—"}</td></tr>
        </table>
      </div>

      <div style="border:1px solid var(--line);padding:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <b>2. Autonomous Camera Agent (Gemini Vision)</b>
          <span class="tag t-ok">${cam.scans_run || 0} scans</span>
        </div>
        <table>
          <tr><td class="muted">Field Extraction Yield</td><td class="mono"><b>${_fmtPct(cam.field_extraction_yield_pct)}</b> (${esc(cam.fields_extracted || "0/0")} core fields)</td></tr>
          <tr><td class="muted">Verified Field Accuracy</td><td class="mono"><b>${_fmtPct(gt.accuracy_pct)}</b> (TP:${gt.tp || 0} FP:${gt.fp || 0} FN:${gt.fn || 0} TN:${gt.tn || 0})</td></tr>
          <tr><td class="muted">Precision / Recall / F1</td><td class="mono">${_fmtPct(gt.precision_pct)} / ${_fmtPct(gt.recall_pct)} / ${_fmtPct(gt.f1_pct)}</td></tr>
          <tr><td class="muted">Vision Scan Latency</td><td class="mono">${_fmtMs(cam.latency)}</td></tr>
        </table>
      </div>

      <div style="border:1px solid var(--line);padding:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <b>3. One-Way Voice Agent (Speaker IAM + RAG)</b>
          <span class="tag t-info">${voc.verify_attempts || 0} commands</span>
        </div>
        <table>
          <tr><td class="muted">Authorized vs Blocked</td><td class="mono"><b>${voc.authorized || 0} authorized</b> / ${voc.blocked_impostor_or_spoof || 0} blocked (${voc.enrollments || 0} enrolled)</td></tr>
          <tr><td class="muted">Avg Acoustic Similarity</td><td class="mono"><b>${_fmtPct(voc.avg_acoustic_similarity_pct)}</b></td></tr>
          <tr><td class="muted">Intent Routing Accuracy</td><td class="mono"><b>${_fmtPct(voc.intent_routing_accuracy_pct)}</b></td></tr>
          <tr><td class="muted">Verify + RAG Latency</td><td class="mono">${_fmtMs(voc.latency)}</td></tr>
        </table>
      </div>

      <div style="border:1px solid var(--line);padding:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <b>4. Payment Reconciliation Engine (Core Solution)</b>
          <span class="tag t-ok">${pay.live_cases_evaluated || 0} checked</span>
        </div>
        <table>
          <tr><td class="muted">Live Decisions</td><td class="mono"><b>${pay.auto_closed || 0} fixed</b> / ${pay.sent_to_human_review || 0} review / ${pay.deferred_negative_ev || 0} deferred</td></tr>
          <tr><td class="muted">Check One + Razorpay Latency</td><td class="mono">${_fmtMs(pay.single_check_razorpay_latency)}</td></tr>
          <tr><td class="muted">UTR Lookup Hit Rate &amp; Speed</td><td class="mono">${_fmtPct(pay.utr_hit_rate_pct)} (${_fmtMs(pay.utr_lookup_latency)})</td></tr>
          <tr><td class="muted">800-Row Unseen ML Holdout</td><td class="mono"><b>AUC ${ml.roc_auc}</b> • ECE ${ml.ece_calibration_error} • Brier ${ml.brier_score}</td></tr>
        </table>
      </div>
    </div>
  `;
}

function exportMetricsJson() {
  if (!_LAST_METRICS) { toast("Refresh metrics first.", "bad"); return; }
  downloadFile("live_runtime_metrics.json", JSON.stringify(_LAST_METRICS, null, 2), "application/json");
}

async function resetLiveMetrics() {
  await api("/api/metrics/reset", {});
  toast("Live metric counters reset to zero.", "ok");
  await loadLiveMetrics();
}

loadLiveMetrics();
