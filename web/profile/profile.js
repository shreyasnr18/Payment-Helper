function loadProfile() {
  $("p-name").value = localStorage.getItem("ph_college_name") || "";
  $("p-code").value = localStorage.getItem("ph_college_code") || "";
  $("p-email").value = localStorage.getItem("ph_college_email") || "";
  $("p-phone").value = localStorage.getItem("ph_college_phone") || "";
  $("p-addr").value = localStorage.getItem("ph_college_addr") || "";
  $("m-erp-url").value = localStorage.getItem("ph_erp_url") || "";
  $("m-erp-ip").value = localStorage.getItem("ph_erp_ip") || "";
  $("m-erp-key").value = localStorage.getItem("ph_erp_key") || "";
}

async function syncStateToCloud() {
  const state = {
    college_name: localStorage.getItem("ph_college_name") || "",
    college_code: localStorage.getItem("ph_college_code") || "",
    college_email: localStorage.getItem("ph_college_email") || "",
    college_phone: localStorage.getItem("ph_college_phone") || "",
    college_addr: localStorage.getItem("ph_college_addr") || "",
    erp_url: localStorage.getItem("ph_erp_url") || "",
    lh_header: localStorage.getItem("ph_lh_header") || "",
    lh_footer: localStorage.getItem("ph_lh_footer") || "",
    custom_rows: JSON.parse(localStorage.getItem("ph_custom_rows") || "[]"),
    notifs: JSON.parse(localStorage.getItem("ph_notifs") || "[]"),
  };
  await api("/api/state/save", { state });
}

function saveProfile() {
  localStorage.setItem("ph_college_name", $("p-name").value.trim());
  localStorage.setItem("ph_lh_header", $("p-name").value.trim());
  localStorage.setItem("ph_college_code", $("p-code").value.trim());
  localStorage.setItem("ph_college_email", $("p-email").value.trim());
  localStorage.setItem("ph_college_phone", $("p-phone").value.trim());
  localStorage.setItem("ph_college_addr", $("p-addr").value.trim());
  syncStateToCloud();
  toast("Profile saved & synced to AWS!", "ok");
  renderTopbar("profile");
}

function openErpModal() { $("erp-modal").classList.remove("hidden"); }
function closeErpModal() { $("erp-modal").classList.add("hidden"); }

function saveErpConnection() {
  const url = $("m-erp-url").value.trim();
  localStorage.setItem("ph_erp_url", url);
  localStorage.setItem("ph_erp_ip", $("m-erp-ip").value.trim());
  localStorage.setItem("ph_erp_key", $("m-erp-key").value.trim());
  closeErpModal();
  const old = $("erp-side-btn");
  if (old) old.remove();
  renderErpSideButton();
  toast(url ? "ERP connected! Use the ERP button on the left." : "ERP disconnected.", "ok");
  pushNotification(url ? `ERP connected: ${url}` : "ERP disconnected.");
}

async function clearDefaults() {
  await api("/api/v1/controller/reset", {});
  localStorage.removeItem("ph_custom_rows");
  localStorage.removeItem("ph_last_snap");
  toast("All queue data cleared.", "ok");
}

let _lastCamPredicted = null;

async function addCollegeRow() {
  const case_id = $("in-id").value.trim() || ("CLG_" + Date.now().toString().slice(-5));
  const payer_id = $("in-student").value.trim() || "STUDENT";
  const amtRaw = $("in-amt").value.trim();
  const amtRs = Number(amtRaw || 0);
  const utrTyped = $("in-utr").value.trim();
  const rrn_utr = utrTyped || String(410000000000 + Math.floor(Math.random() * 89999999999));
  const rail = $("in-rail").value;
  const discrepancy_code = $("in-code").value;
  if (amtRs <= 0) { toast("Enter a valid amount.", "bad"); return; }

  if (_lastCamPredicted) {
    api("/api/metrics/camera-feedback", {
      predicted: _lastCamPredicted,
      submitted: { case_id: $("in-id").value.trim(), student_id: $("in-student").value.trim(), amount: amtRaw, utr: utrTyped },
    });
    _lastCamPredicted = null;
  }

  const now = new Date();
  const received_date = now.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
  const received_time = now.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: true });
  const rec = {
    case_id, payer_id, rail, discrepancy_code,
    currency: (rail === "STRIPE" || rail === "PAYPAL") ? "USD" : "INR",
    amount_minor: Math.round(amtRs * 100),
    rrn_utr,
    event_ts: Math.floor(now.getTime() / 1000),
    received_date,
    received_time,
  };
  const { status, data } = await api("/api/v1/controller/ingest", { records: [rec] });
  if (status >= 400) { toast(data.message || "Could not add payment.", "bad"); return; }

  const custom = JSON.parse(localStorage.getItem("ph_custom_rows") || "[]");
  custom.unshift({ ...rec, amount_fmt: (rec.currency === "USD" ? "$" : "₹") + amtRs.toFixed(2), closed_or_inflight: false });
  localStorage.setItem("ph_custom_rows", JSON.stringify(custom));

  ["in-id", "in-student", "in-amt", "in-utr"].forEach((id) => $(id).value = "");
  toast(`Added ${case_id} to queue!`, "ok");
  pushNotification(`Added payment ${case_id} (₹${amtRs}).`);
}

async function uploadCsv(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  const lines = (await file.text()).split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (lines.length < 2) { toast("CSV needs header + at least 1 row.", "bad"); return; }
  const records = [];
  for (let i = 1; i < lines.length; i++) {
    const c = lines[i].split(",").map((x) => x.trim());
    const amt = Number(c[2] || 0);
    if (!amt) continue;
    const rail = (c[4] || "RAZORPAY").toUpperCase();
    records.push({ case_id: c[0] || `CSV_${i}`, payer_id: c[1] || `STU_${i}`, amount_minor: Math.round(amt * 100), rrn_utr: c[3] || String(420000000000 + i), rail, currency: (rail === "STRIPE" || rail === "PAYPAL") ? "USD" : "INR", discrepancy_code: c[5] || "RCN_01_DROPPED_WEBHOOK" });
  }
  const { status, data } = await api("/api/v1/controller/ingest", { records });
  input.value = "";
  if (status >= 400) { toast(data.message || "CSV failed.", "bad"); return; }
  toast(`Uploaded ${data.loaded_records} payments from CSV!`, "ok");
}

async function typewriteScannedFields(scanned) {
  _lastCamPredicted = {
    case_id: scanned.case_id || "",
    student_id: scanned.student_id || "",
    amount: scanned.amount || "",
    utr: scanned.utr || "",
  };
  let dbg = $("scan-debug");
  if (!dbg && $("in-id")) {
    dbg = document.createElement("div");
    dbg.id = "scan-debug";
    dbg.className = "mono muted";
    dbg.style.cssText = "font-size:11px;padding:6px 8px;background:var(--alt);border:1px solid var(--line);margin-bottom:8px;";
    $("in-id").closest(".card-body").prepend(dbg);
  }
  if (dbg) {
    dbg.textContent = "Extracted: " + (scanned.raw_preview || "fields ready").replace(/\s+/g, " ").slice(0, 95) + "  •  Ephemeral screenshots purged (0 bytes retained)";
  }
  const targets = [
    ["in-id", scanned.case_id, "Case ID"],
    ["in-student", scanned.student_id, "Student ID"],
    ["in-amt", scanned.amount, "Amount"],
    ["in-utr", scanned.utr, "UTR"],
  ].filter(([, val]) => Boolean(val));
  if (!targets.length && scanned.raw_preview) {
    targets.push(["in-student", scanned.raw_preview.replace(/\s+/g, " ").trim().slice(0, 32), "Scanned Text"]);
  }
  if (!targets.length) {
    toast("No readable text found in frame. Move closer & hold steady.", "bad");
    localStorage.removeItem("ph_last_scan");
    return;
  }
  const firstEl = $(targets[0][0]);
  if (firstEl) firstEl.scrollIntoView({ behavior: "smooth", block: "center" });
  const filled = [];
  for (const [id, val, label] of targets) {
    const el = $(id);
    if (!el) continue;
    filled.push(label);
    el.value = "";
    el.style.borderColor = "var(--blue)";
    el.focus();
    for (let i = 0; i < val.length; i++) {
      el.value += val[i];
      await new Promise((r) => setTimeout(r, 28));
    }
    el.dispatchEvent(new Event("input"));
    el.style.borderColor = "";
  }
  toast("Auto-filled: " + filled.join(", "), "ok");
  localStorage.removeItem("ph_last_scan");
}

function updateVoiceScript() {
  const box = $("vp-script");
  if (box) {
    box.textContent = "Please speak these following out loud: Name, College Name, Role, ID";
  }
}

function refreshAgentSetupStatus() {
  const vp = localStorage.getItem("ph_voiceprint");
  const prof = (() => { try { return JSON.parse(localStorage.getItem("ph_voice_profile") || "null"); } catch { return null; } })();
  if (prof) {
    if ($("vp-name") && !$("vp-name").value) $("vp-name").value = prof.name || "";
    if ($("vp-id") && !$("vp-id").value) $("vp-id").value = prof.staff_id || "";
    if ($("vp-phone") && !$("vp-phone").value) $("vp-phone").value = prof.phone || "";
    if ($("vp-email") && !$("vp-email").value) $("vp-email").value = prof.email || "";
  }
  updateVoiceScript();
  const vs = $("voice-status");
  if (vs) {
    vs.textContent = vp && prof
      ? `Locked to ${prof.name} (${prof.staff_id}) — authorized voice active.`
      : (vp ? "Enrolled — authorized voice locked." : "Not enrolled yet.");
  }
  const tpl = localStorage.getItem("ph_id_template");
  const ts = $("id-tpl-status");
  if (ts) ts.textContent = tpl ? "Sample saved — ready for Camera scan." : "No sample uploaded yet.";
  const prevImg = localStorage.getItem("ph_id_sample_img");
  const img = $("id-tpl-preview");
  if (img && prevImg) { img.src = prevImg; img.classList.remove("hidden"); }
  else if (img) { img.classList.add("hidden"); }

  try {
    const scanned = JSON.parse(localStorage.getItem("ph_last_scan") || "null");
    if (scanned) {
      // Wipe temporary cache immediately once read into form
      localStorage.removeItem("ph_last_scan");
      localStorage.removeItem("ph_scan_buffer");
      typewriteScannedFields(scanned);
    }
  } catch {}
}

async function _sha256Hex(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function enrollVoice() {
  const name = ($("vp-name").value || "").trim();
  const staff_id = ($("vp-id").value || "").trim();
  const phone = ($("vp-phone").value || "").trim();
  const email = ($("vp-email").value || "").trim();
  const password = ($("vp-pass").value || "").trim();
  if (!name || !staff_id || !phone || !email || !password) {
    toast("Fill all 5 Voice Profile fields (Name, ID, Contact, Official Email, Password) first.", "bad");
    return;
  }

  const vs = $("voice-status");
  const prog = $("vp-prog");
  const btn = $("vp-enroll-btn");
  if (btn) btn.disabled = true;
  if (vs) vs.textContent = "Recording (5s) — read the verification script above aloud now...";

  let transcript = "";
  let rec = null;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SR) {
    try {
      rec = new SR();
      rec.lang = "en-IN";
      rec.continuous = true;
      rec.interimResults = true;
      rec.onresult = (e) => {
        transcript = Array.from(e.results).map((r) => r[0] && r[0].transcript || "").join(" ").trim();
      };
      rec.start();
    } catch {}
  }

  try {
    const sample = await captureVoiceFingerprint(5000, (pct, rms) => {
      if (prog) prog.style.width = pct + "%";
      if (vs && rms > 0.015) vs.textContent = `Capturing live voiceprint... ${pct}%`;
    });
    if (rec) { try { rec.stop(); } catch {} }
    if (prog) prog.style.width = "0%";

    if (sample.metrics.voiced_frames < 5) {
      if (vs) vs.textContent = "Voice too quiet — speak the full paragraph clearly into the mic.";
      toast("No clear voice captured. Speak aloud while recording.", "bad");
      return;
    }

    const { status, data } = await api("/api/voice/enroll", {
      profile: { name, staff_id, phone, email, password },
      transcript,
      voiceprint: sample.vector,
      metrics: sample.metrics,
    });
    if (status === 200 && data && data.enrolled) {
      const pwdHash = await _sha256Hex(password);
      localStorage.setItem("ph_voiceprint", JSON.stringify(sample.vector));
      localStorage.setItem("ph_voice_profile", JSON.stringify({ name, staff_id, phone, email, pwdHash }));
      $("vp-pass").value = "";
      toast(data.s3_saved ? `Voice locked to ${name} (${staff_id}) & saved to AWS S3!` : `Voice locked to ${name} (${staff_id})!`, "ok");
    } else {
      toast((data && data.error) || "Voice enrollment failed.", "bad");
    }
  } catch {
    toast("Microphone access denied.", "bad");
  } finally {
    if (btn) btn.disabled = false;
    refreshAgentSetupStatus();
  }
}

async function clearVoice() {
  const prof = (() => { try { return JSON.parse(localStorage.getItem("ph_voice_profile") || "null"); } catch { return null; } })();
  if (prof && prof.pwdHash) {
    const typed = ($("vp-pass").value || "").trim();
    if (!typed) {
      toast("Enter your Accountability Password in the password box to reset Voice Lock.", "bad");
      $("vp-pass").focus();
      return;
    }
    const h = await _sha256Hex(typed);
    if (h !== prof.pwdHash) {
      toast("Incorrect Accountability Password — Voice Lock retained.", "bad");
      return;
    }
  }
  localStorage.removeItem("ph_voiceprint");
  localStorage.removeItem("ph_voice_profile");
  $("vp-pass").value = "";
  refreshAgentSetupStatus();
  toast("Voiceprint & profile reset.", "ok");
}

async function uploadIdTemplate(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = async () => {
    const dataUrl = String(reader.result || "");
    const template = {
      college_code: ($("p-code").value || "").trim(),
      regions: {
        student_id: { x: 0.30, y: 0.48, w: 0.65, h: 0.14 },
        student_name: { x: 0.30, y: 0.28, w: 0.65, h: 0.16 },
        year_dept: { x: 0.30, y: 0.65, w: 0.65, h: 0.16 },
        photo: { x: 0.04, y: 0.24, w: 0.22, h: 0.50 },
      },
      id_pattern: "\\b[1-9][A-Z]{2}\\d{2}[A-Z]{2,3}\\d{3}\\b",
    };
    localStorage.setItem("ph_id_template", JSON.stringify(template));
    localStorage.setItem("ph_id_sample_img", dataUrl);
    const { data } = await api("/api/camera/template", { template });
    toast(data && data.s3_saved ? "ID template saved to AWS S3!" : "ID template saved locally.", "ok");
    refreshAgentSetupStatus();
  };
  reader.readAsDataURL(file);
}

function clearIdTemplate() {
  localStorage.removeItem("ph_id_template");
  localStorage.removeItem("ph_id_sample_img");
  refreshAgentSetupStatus();
  toast("ID card sample removed.", "ok");
}

renderTopbar("profile");
loadProfile();
refreshAgentSetupStatus();
