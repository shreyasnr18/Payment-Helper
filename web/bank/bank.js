const FIELDS = ["b-bank-email","b-uid","b-phone","b-amt","b-utr","b-branch","b-ifsc","b-acc","b-app","b-loc","b-issue"];

function onBankSelect() {
  const [name, email] = $("b-bank").value.split("|");
  $("b-bank-email").value = email;
  updatePreview();
}

function buildLetter() {
  const g = (id) => ($(id).value || "").trim() || "—";
  const bankName = ($("b-bank").value || "Bank|").split("|")[0];
  const college = localStorage.getItem("ph_lh_header") || "College Accounts Office";
  return [
    `To: ${bankName} (${g("b-bank-email")})`,
    `From: ${college}`,
    `Subject: Stuck Payment Trace — UTR ${g("b-utr")}`,
    "",
    `Student / User ID : ${g("b-uid")}`,
    `Phone Number      : ${g("b-phone")}`,
    `Amount            : ₹${g("b-amt")}`,
    `UTR / RRN         : ${g("b-utr")}`,
    `Bank / Branch     : ${bankName} — ${g("b-branch")}`,
    `IFSC Code         : ${g("b-ifsc")}`,
    `Account Number    : ${g("b-acc")}`,
    `UPI App           : ${g("b-app")}`,
    `Location          : ${g("b-loc")}`,
    `Issue Summary     : ${g("b-issue")}`,
    "",
    "Please confirm credit to the institution account or T+5 auto-reversal under RBI/2019-20/67.",
  ].join("\n");
}

function updatePreview() { $("bank-preview").textContent = buildLetter(); }

async function sendBankEmail() {
  const btn = $("send-bank-btn");
  btn.disabled = true; btn.textContent = "Sending...";
  try {
    const { status, data } = await api("/api/v1/controller/bank-email", {
      subject: `Stuck Payment Trace — UTR ${$("b-utr").value.trim() || "Pending"}`,
      message: buildLetter(),
    });
    const ok = status === 200 && data.sent;
    toast(ok ? "Email sent via AWS SNS!" : "Saved & queued (configure SNS topic to dispatch).", ok ? "ok" : "info");
    pushNotification(`Bank email ${ok ? "sent" : "queued"} for UTR ${$("b-utr").value.trim() || "—"}.`);
  } finally {
    btn.disabled = false; btn.textContent = "Send Email to Bank";
  }
}

function recordBankReply(outcome) {
  const utr = $("b-utr").value.trim() || "payment";
  const msg = `Bank reply for ${utr}: ${outcome === "CREDITED" ? "Credited to college account." : "Refund initiated to student."}`;
  toast(msg, "ok");
  pushNotification(msg);
}

async function autoFillForwardedIssue() {
  let row = null;
  try {
    row = JSON.parse(localStorage.getItem("ph_bank_forward") || "null");
  } catch {}
  if (!row) return;
  localStorage.removeItem("ph_bank_forward");

  const phone = (localStorage.getItem("ph_college_phone") || "").trim();
  const loc = (localStorage.getItem("ph_college_addr") || "").trim();
  const when = [row.received_date, row.received_time].filter(Boolean).join(" at ");
  const issueText = `Payment ID ${row.case_id} (${row.amount_fmt || ("₹" + row.amount_plain)})${when ? " on " + when : ""} has NOT reached the college bank account. ${row.reason || ""} Please trace UTR/Ref ${row.rrn_utr || row.case_id} and confirm credit or T+5 reversal.`;

  const targets = [
    ["b-uid", row.payer_id || row.case_id],
    ["b-phone", phone],
    ["b-amt", row.amount_plain || ""],
    ["b-utr", row.rrn_utr || row.case_id],
    ["b-app", row.rail || "RAZORPAY"],
    ["b-loc", loc],
    ["b-issue", issueText],
  ].filter(([, val]) => Boolean(val));

  for (const [id, val] of targets) {
    const el = $(id);
    if (!el) continue;
    el.value = "";
    el.style.borderColor = "var(--blue)";
    el.focus();
    const speed = id === "b-issue" ? 8 : 20;
    for (let i = 0; i < val.length; i++) {
      el.value += val[i];
      updatePreview();
      await new Promise((r) => setTimeout(r, speed));
    }
    el.style.borderColor = "";
  }
  toast("Issue details auto-filled — click Send Email to Bank.", "ok");
  const sendBtn = $("send-bank-btn");
  if (sendBtn) sendBtn.focus();
}

FIELDS.forEach((id) => $(id).addEventListener("input", updatePreview));
renderTopbar("bank");
onBankSelect();
autoFillForwardedIssue();
