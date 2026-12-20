async function checkUtr() {
  const q = $("utr-q").value.trim();
  if (!q) return;
  const { data } = await api("/api/v1/controller/utr-lookup?q=" + encodeURIComponent(q));
  if (!data.found) {
    $("utr-out").innerHTML = `<div class="card" style="border-color:var(--coral);background:var(--coral-bg);padding:14px;">
      <b>Not Found in Gateway or Bank</b>
      <p style="margin:6px 0 0;">${esc(data.guidance)}</p>
    </div>`;
    return;
  }
  $("utr-out").innerHTML = `<div class="card" style="border-color:var(--sage);background:var(--sage-bg);padding:14px;">
    <b>Found: ${esc(data.case_id)}</b> (${esc(data.rail)})<br>
    Amount: <b class="mono">${esc(data.amount_fmt)}</b> · UTR: <b class="mono">${esc(data.rrn_utr)}</b><br>
    Current Status: <b class="mono">${esc(data.ledger_status)}</b>
  </div>`;
}

async function askHelper() {
  const q = $("rag-q").value.trim();
  if (!q) return;
  const { data } = await api("/api/v1/controller/rag-qa", { question: q });
  $("rag-out").innerHTML = `<div class="card" style="background:var(--alt);padding:14px;">
    <div style="margin-bottom:6px;"><span class="tag t-info">Sources: ${esc((data.cited_fact_ids || []).join(", "))}</span></div>
    <div>${esc(data.answer)}</div>
  </div>`;
}

renderTopbar("utr-help");
