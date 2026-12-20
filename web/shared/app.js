const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg, kind = "info") {
  let box = $("toasts");
  if (!box) {
    box = document.createElement("div");
    box.id = "toasts";
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function api(path, body) {
  const opts = body !== undefined
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const r = await fetch(path, opts);
  const data = await r.json();
  return { status: r.status, data };
}

function renderTopbar(activePage) {
  const nav = $("shared-topbar");
  if (!nav) return;
  const links = [
    ["/", "Home", "home"],
    ["/reconcile", "Check", "reconcile"],
    ["/exceptions", "Review", "exceptions"],
    ["/utr-help", "Lookup", "utr-help"],
    ["/bank", "Bank", "bank"],
    ["/export", "Export", "export"],
  ];
  const notifs = getNotifications();
  const initials = (localStorage.getItem("ph_college_name") || "CL").slice(0, 2).toUpperCase();
  nav.innerHTML = `
    <div class="nav-left">
      <a class="brand" href="/"><span class="brand-box">FC</span><span>Payment Helper</span></a>
      <nav class="nav-links">
        ${links.map(([href, label, key]) => `<a class="nav-link ${activePage === key ? "active" : ""}" href="${href}">${label}</a>`).join("")}
      </nav>
    </div>
    <div class="nav-right">
      <button class="bell-btn" onclick="toggleNotifPanel()" title="Notifications" style="color:var(--ink);">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>
        <span class="bell-badge" id="bell-count">${notifs.length}</span>
      </button>
      <a class="profile-btn" href="/profile" title="Profile & ERP Setup">${esc(initials)}</a>
    </div>
  `;
  renderAgentDock();
  maybeRenderQuickTour();
}

function renderAgentDock() {
  if ($("agent-dock")) return;
  const dock = document.createElement("div");
  dock.id = "agent-dock";
  dock.className = "agent-dock no-print";
  dock.innerHTML = `
    <button id="dock-mic-btn" class="dock-btn dock-mic" onclick="toggleVoiceAgent()" title="Voice Command (one-way)">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square"><rect x="9" y="2" width="6" height="12"/><path d="M5 10v2a7 7 0 0 0 14 0v-2"/><line x1="12" y1="19" x2="12" y2="22"/></svg>
    </button>
    <button id="dock-cam-btn" class="dock-btn dock-cam" onclick="openCameraScanner()" title="Scan Student ID Card">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
    </button>
  `;
  document.body.appendChild(dock);
}

/* ---------- One-Way Voice Agent (IAM + Anti-Spoof + Sick-Voice Grace + Voice RAG) ---------- */
let _voiceActive = false;
async function captureVoiceFingerprint(durationMs = 2800, onProgress = null) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  src.connect(analyser);
  const freq = new Uint8Array(analyser.frequencyBinCount);
  const time = new Uint8Array(analyser.fftSize);
  const bins = new Array(16).fill(0);
  const zcrs = [];
  const energies = [];
  const start = performance.now();
  let voicedFrames = 0;
  let flatSum = 0;
  let hfSum = 0;
  while (performance.now() - start < durationMs) {
    const elapsed = performance.now() - start;
    analyser.getByteFrequencyData(freq);
    analyser.getByteTimeDomainData(time);
    let z = 0;
    let e = 0;
    for (let i = 1; i < time.length; i++) {
      if ((time[i - 1] < 128 && time[i] >= 128) || (time[i - 1] >= 128 && time[i] < 128)) z++;
      const v = (time[i] - 128) / 128;
      e += v * v;
    }
    const rms = Math.sqrt(e / time.length);
    let peak = 0;
    for (let i = 0; i < freq.length; i++) if (freq[i] > peak) peak = freq[i];

    if (onProgress) {
      onProgress(Math.min(100, Math.round((elapsed / durationMs) * 100)), rms);
    }

    // Sample ONLY active voiced frames — skip silent pause frames so silence never looks like flat noise!
    if (rms > 0.012 && peak > 20) {
      for (let i = 0; i < 16; i++) {
        let s = 0;
        for (let j = 0; j < 8; j++) s += freq[i * 8 + j] || 0;
        bins[i] += s / 8;
      }
      zcrs.push(z / time.length);
      energies.push(rms);
      const vals = Array.from(freq).slice(1, 64).map((x) => Math.max(x, 0.5));
      const geo = Math.exp(vals.reduce((a, b) => a + Math.log(b), 0) / vals.length);
      const arith = vals.reduce((a, b) => a + b, 0) / vals.length;
      flatSum += geo / Math.max(arith, 0.5);
      const low = vals.slice(0, 36).reduce((a, b) => a + b, 0);
      const high = vals.slice(36).reduce((a, b) => a + b, 0);
      hfSum += high / Math.max(low + high, 0.5);
      voicedFrames++;
    }
    await new Promise((r) => setTimeout(r, 55));
  }
  stream.getTracks().forEach((t) => t.stop());
  ctx.close();
  const denom = Math.max(voicedFrames, 1);
  const norm = bins.map((v) => +(v / denom).toFixed(4));
  const zMean = zcrs.reduce((a, b) => a + b, 0) / denom;
  const zVar = zcrs.reduce((a, b) => a + (b - zMean) ** 2, 0) / denom;
  const eMean = energies.reduce((a, b) => a + b, 0) / denom;
  const jitter = energies.reduce((a, b) => a + Math.abs(b - eMean), 0) / Math.max(denom * Math.max(eMean, 0.001), 1);
  return {
    vector: norm,
    metrics: {
      voiced_frames: voicedFrames,
      spectral_flatness: voicedFrames ? +(flatSum / denom).toFixed(4) : 0.2,
      hf_rolloff_ratio: voicedFrames ? +(hfSum / denom).toFixed(4) : 0.25,
      zcr_variance: +zVar.toFixed(6),
      pitch_jitter: +jitter.toFixed(4),
    },
  };
}

function executeVoiceCommand(cmd) {
  if (!cmd || !cmd.matched) return;
  if (cmd.action === "navigate" && cmd.target) {
    location.href = cmd.target;
  } else if (cmd.action === "run_daily_check") {
    if (location.pathname !== "/reconcile") { location.href = "/reconcile"; return; }
    const btn = document.querySelector("[onclick*='runDailyCheck']");
    if (btn) btn.click();
  } else if (cmd.action === "print_a4") {
    applyLetterheadPrint();
  } else if (cmd.action === "open_camera") {
    openCameraScanner();
  } else if (cmd.action === "close_modal") {
    const cam = $("cam-overlay"); if (cam) cam.remove();
    const erp = $("erp-overlay"); if (erp) erp.remove();
  } else if (cmd.action === "fill_field" && cmd.target && cmd.value) {
    const el = $(cmd.target === "manual_name" ? "m-name" : "m-id");
    if (el) { el.value = cmd.value; el.dispatchEvent(new Event("input")); }
  } else if (cmd.action === "lookup_utr" && cmd.value) {
    location.href = "/utr-help?q=" + encodeURIComponent(cmd.value);
  }
}

async function toggleVoiceAgent() {
  const btn = $("dock-mic-btn");
  if (_voiceActive) return;
  const enrolled = (() => { try { return JSON.parse(localStorage.getItem("ph_voiceprint") || "null"); } catch { return null; } })();
  if (!enrolled) {
    toast("Enroll your voice in Profile first.", "bad");
    return;
  }
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    toast("Browser speech recognition unavailable.", "bad");
    return;
  }
  _voiceActive = true;
  if (btn) btn.classList.add("listening");
  try {
    const rec = new SR();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    const transcriptP = new Promise((resolve) => {
      rec.onresult = (e) => resolve((e.results[0] && e.results[0][0] && e.results[0][0].transcript) || "");
      rec.onerror = () => resolve("");
      rec.onend = () => resolve("");
    });
    rec.start();
    const sample = await captureVoiceFingerprint(2800);
    const transcript = await transcriptP;
    try { rec.stop(); } catch {}
    if (!sample.metrics.voiced_frames) {
      toast("No speech detected — speak clearly into the mic.", "bad");
      return;
    }
    const { data } = await api("/api/voice/verify", {
      enrolled_voiceprint: enrolled,
      live_voiceprint: sample.vector,
      metrics: sample.metrics,
      transcript,
    });
    if (data && !data.authorized) {
      toast(`Unauthorized voice blocked (${data.reason || "VOICEPRINT_MISMATCH"}).`, "bad");
      return;
    }
    if (data && data.authorized && data.command && data.command.matched) {
      if (data.mode === "VERIFIED_SICK_GRACE") toast("Voice accepted (sick-voice tolerance).", "ok");
      executeVoiceCommand(data.command);
    } else if (transcript) {
      toast(`Voice verified — unrecognized command: "${transcript}"`, "info");
    }
  } catch {
    // Silent fail on unauthenticated or cancelled capture
  } finally {
    _voiceActive = false;
    if (btn) btn.classList.remove("listening");
  }
}

/* ---------- Autonomous Hands-Free 2-Screenshot Camera Agent (Zero Clicks: 5s ID + 5s Payment -> Auto-Reroute & Fill) ---------- */
let _camStream = null;
let _camRunToken = 0;

function _grabFrameCanvas(maxW = 640) {
  const v = $("cam-video");
  if (!v || !v.videoWidth) return null;
  const scale = Math.min(1, maxW / v.videoWidth);
  const c = document.createElement("canvas");
  c.width = Math.round(v.videoWidth * scale);
  c.height = Math.round(v.videoHeight * scale);
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  return c;
}

function _flashShutter() {
  const fl = $("cam-flash");
  if (!fl) return;
  fl.style.opacity = "0.88";
  setTimeout(() => { if (fl) fl.style.opacity = "0"; }, 130);
}

async function _countdown(seconds, token, onTick) {
  const steps = seconds * 10;
  for (let i = 0; i <= steps; i++) {
    if (token !== _camRunToken || !$("cam-overlay")) return false;
    const rem = Math.max(1, Math.ceil((steps - i) / 10));
    const pct = Math.min(100, Math.round((i / steps) * 100));
    onTick(rem, pct);
    if (i < steps) await new Promise((r) => setTimeout(r, 100));
  }
  return token === _camRunToken && Boolean($("cam-overlay"));
}

async function openCameraScanner() {
  let ov = $("cam-overlay");
  if (ov) { closeCameraScanner(); return; }
  const token = ++_camRunToken;
  ov = document.createElement("div");
  ov.id = "cam-overlay";
  ov.className = "modal-backdrop";
  ov.innerHTML = `<div class="modal-card" style="width:min(640px,96vw);padding:16px;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <b>Autonomous Camera Agent</b>
      <button class="btn btn-sm" onclick="closeCameraScanner()">Close</button>
    </div>
    <div style="position:relative;border:1px solid var(--ink);background:#111;aspect-ratio:16/10;overflow:hidden;">
      <video id="cam-video" autoplay playsinline style="width:100%;height:100%;object-fit:cover;"></video>
      <div id="cam-flash" style="position:absolute;inset:0;background:#fff;opacity:0;pointer-events:none;transition:opacity 110ms ease;"></div>
      <img id="cam-shot1-thumb" class="hidden" alt="Shot 1" style="position:absolute;left:10px;bottom:10px;width:110px;border:2px solid var(--sage);background:#fff;box-shadow:0 4px 12px rgba(0,0,0,.35);">
    </div>
    <div style="height:5px;background:var(--line);margin-top:8px;overflow:hidden;">
      <div id="cam-prog" style="height:100%;width:0%;background:var(--blue);transition:width 95ms linear;"></div>
    </div>
    <div id="cam-status" class="mono" style="font-size:12.5px;margin-top:8px;padding:9px 11px;background:var(--blue-bg);color:var(--blue);border:1px solid var(--blue);font-weight:600;">
      Starting camera...
    </div>
  </div>`;
  document.body.appendChild(ov);
  try {
    _camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    if (token !== _camRunToken || !$("cam-overlay")) {
      _camStream.getTracks().forEach((t) => t.stop());
      return;
    }
    const v = $("cam-video");
    if (v) {
      v.srcObject = _camStream;
      await new Promise((res) => {
        if (v.videoWidth > 0) return res();
        v.onloadedmetadata = () => res();
        setTimeout(res, 1500);
      });
    }
    _runAutonomousCapture(token);
  } catch (e) {
    const st = $("cam-status");
    if (st) st.textContent = "Camera access denied or unavailable.";
  }
}

function closeCameraScanner() {
  _camRunToken++;
  if (_camStream) { _camStream.getTracks().forEach((t) => t.stop()); _camStream = null; }
  const ov = $("cam-overlay");
  if (ov) ov.remove();
}

async function _runAutonomousCapture(token) {
  const st = $("cam-status");
  const prog = $("cam-prog");

  // Autonomous Step 1: 5-second hold on Student ID Card
  const ok1 = await _countdown(5, token, (rem, pct) => {
    if (st) st.textContent = `Step 1 of 2: Show Student ID Card — Auto-screenshot in ${rem}s...`;
    if (prog) { prog.style.background = "var(--blue)"; prog.style.width = pct + "%"; }
  });
  if (!ok1) return;

  const shot1 = _grabFrameCanvas(640);
  if (!shot1) { if (st) st.textContent = "Camera frame unavailable."; return; }
  _flashShutter();
  const th = $("cam-shot1-thumb");
  if (th) { th.src = shot1.toDataURL("image/jpeg", 0.7); th.classList.remove("hidden"); }

  // Autonomous Step 2: 5-second hold on Payment Details
  if (st) {
    st.style.background = "var(--sage-bg)";
    st.style.color = "var(--sage)";
    st.style.borderColor = "var(--sage)";
  }
  const ok2 = await _countdown(5, token, (rem, pct) => {
    if (st) st.textContent = `Screenshot 1 taken! Show Payment Details — Auto-screenshot in ${rem}s...`;
    if (prog) { prog.style.background = "var(--sage)"; prog.style.width = pct + "%"; }
  });
  if (!ok2) return;

  const shot2 = _grabFrameCanvas(640);
  if (!shot2) return;
  _flashShutter();
  if (st) st.textContent = "Screenshot 2 taken! Extracting & auto-filling details...";
  if (prog) prog.style.width = "100%";

  try {
    const combo = document.createElement("canvas");
    combo.width = shot1.width + shot2.width;
    combo.height = Math.max(shot1.height, shot2.height);
    const cctx = combo.getContext("2d");
    cctx.fillStyle = "#ffffff";
    cctx.fillRect(0, 0, combo.width, combo.height);
    cctx.drawImage(shot1, 0, 0);
    cctx.drawImage(shot2, shot1.width, 0);
    let imgB64 = combo.toDataURL("image/jpeg", 0.74);
    // Ephemeral cache wipe: destroy all pixel buffers & preview thumbnail immediately after encoding
    shot1.width = shot1.height = 0;
    shot2.width = shot2.height = 0;
    combo.width = combo.height = 0;
    if (th) { th.removeAttribute("src"); th.classList.add("hidden"); }

    const { status, data } = await api("/api/camera/scan", { image_base64: imgB64 });
    imgB64 = "";
    if (token !== _camRunToken) return;
    if (status !== 200 || !data || !data.ok) {
      const msg = (data && (data.hint || data.error)) || `Scan failed (HTTP ${status}).`;
      if (st) st.textContent = msg;
      toast(msg, "bad");
      return;
    }

    const merged = {
      student_name: data.student_name || "",
      student_id: data.student_id || "",
      year_dept: data.year_dept || "",
      utr: data.utr || "",
      amount: data.amount || "",
      case_id: data.case_id || "",
      raw_preview: `ID:${data.student_id || "-"} | PAY:${data.case_id || "-"} | AMT:${data.amount || "-"}`,
    };
    localStorage.setItem("ph_last_scan", JSON.stringify(merged));
    closeCameraScanner();
    if (location.pathname !== "/profile") {
      location.href = "/profile";
    } else if (typeof typewriteScannedFields === "function") {
      typewriteScannedFields(merged);
    }
  } catch (err) {
    if (st) st.textContent = "Scan error: " + err.message;
  }
}

function renderErpSideButton() {
  if ($("erp-side-btn")) return;
  const url = (localStorage.getItem("ph_erp_url") || "").trim();
  const btn = document.createElement("button");
  btn.id = "erp-side-btn";
  btn.className = "erp-pill no-print";
  btn.innerHTML = `<span class="dot" style="color:${url ? "var(--sage)" : "var(--muted)"}"></span> ${url ? "ERP" : "Add ERP"}`;
  btn.onclick = () => {
    if (!url) { location.href = "/profile"; return; }
    openErpOverlay(url);
  };
  document.body.appendChild(btn);
}

function openErpOverlay(url) {
  let ov = $("erp-overlay");
  if (ov) { ov.remove(); return; }
  ov = document.createElement("div");
  ov.id = "erp-overlay";
  ov.className = "modal-backdrop";
  ov.innerHTML = `<div class="modal-card" style="width:min(960px,96vw);height:82vh;display:flex;flex-direction:column;padding:12px;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
      <b class="mono" style="font-size:12.5px;">College ERP — ${esc(url)}</b>
      <div style="display:flex;gap:8px;">
        <a class="btn btn-sm" href="/profile">Settings</a>
        <button class="btn btn-sm btn-dark" onclick="$('erp-overlay').remove()">Close</button>
      </div>
    </div>
    <iframe src="${esc(url)}" style="flex:1;border:1px solid var(--line);width:100%;background:#fff;"></iframe>
  </div>`;
  document.body.appendChild(ov);
}

function getNotifications() {
  try { return JSON.parse(localStorage.getItem("ph_notifs") || "[]"); } catch (e) { return []; }
}
function pushNotification(text) {
  const list = getNotifications();
  list.unshift({ text, time: new Date().toLocaleTimeString() });
  localStorage.setItem("ph_notifs", JSON.stringify(list.slice(0, 20)));
  const b = $("bell-count");
  if (b) b.textContent = list.length;
}
function toggleNotifPanel() {
  let p = $("notif-panel");
  if (p) { p.remove(); return; }
  const list = getNotifications();
  p = document.createElement("div");
  p.id = "notif-panel";
  p.className = "notif-panel";
  p.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
    <b>Notifications</b>
    <button class="btn btn-sm" onclick="localStorage.removeItem('ph_notifs');toggleNotifPanel();renderTopbar('');">Clear</button>
  </div>` + (list.length ? list.map((n) => `<div class="notif-item"><div>${esc(n.text)}</div><div class="muted mono" style="font-size:11px;">${esc(n.time)}</div></div>`).join("") : `<div class="muted" style="padding:12px;">No notifications yet.</div>`);
  document.body.appendChild(p);
}

function applyLetterheadPrint() {
  const h = localStorage.getItem("ph_lh_header") || "";
  const f = localStorage.getItem("ph_lh_footer") || "";
  let hd = $("print-lh-head");
  let ft = $("print-lh-foot");
  if (h && !hd) {
    hd = document.createElement("div");
    hd.id = "print-lh-head";
    hd.className = "print-only";
    hd.style.cssText = "border-bottom:2px solid #111;padding-bottom:10px;margin-bottom:18px;text-align:center;font-weight:700;font-size:18px;";
    hd.textContent = h;
    document.body.prepend(hd);
  }
  if (f && !ft) {
    ft = document.createElement("div");
    ft.id = "print-lh-foot";
    ft.className = "print-only";
    ft.style.cssText = "border-top:1px solid #999;padding-top:8px;margin-top:24px;text-align:center;font-size:11px;color:#555;";
    ft.textContent = f;
    document.body.appendChild(ft);
  }
  window.print();
}

async function refreshDutySwitch() {
  const { status, data } = await api("/api/v1/controller/snapshot");
  if (status !== 200) return;
  const btn = $("duty-switch-btn");
  const lbl = $("duty-switch-lbl");
  if (btn && lbl) {
    btn.className = "switch-btn " + (data.duty_switch_armed ? "on" : "off");
    lbl.textContent = data.duty_switch_armed ? "Agents: ON" : "Agents: OFF";
  }
  return data;
}

async function toggleDutySwitch() {
  const snap = await refreshDutySwitch();
  const next = !(snap && snap.duty_switch_armed);
  const { status, data } = await api("/api/v1/controller/duty-switch", { armed: next });
  if (status === 200) {
    toast(data.armed ? "Agents turned ON." : "Agents turned OFF. No changes can be made.", data.armed ? "ok" : "bad");
    await refreshDutySwitch();
  }
}

/* ---------- Focused Rectangular Spotlight Quick Tour (Starts on Check tab, never Home) ---------- */
const TOUR_STEPS = [
  {
    path: "/reconcile",
    selector: "#run-btn",
    title: "1 / 6 · Daily Check",
    body: "Click Run Daily Check to verify live Razorpay payments and write audit bundles to AWS S3.",
  },
  {
    path: "/exceptions",
    selector: "#exc-list",
    title: "2 / 6 · Bank Receipt Review",
    body: "See which payments reached the college bank account. Any unreceived payment has a Forward → button.",
  },
  {
    path: "/utr-help",
    selector: "#utr-q",
    title: "3 / 6 · Payment Lookup",
    body: "Paste any Payment ID or 12-digit UPI UTR to check its verified ledger status instantly.",
  },
  {
    path: "/bank",
    selector: "#send-bank-btn",
    title: "4 / 6 · Bank Escalation",
    body: "Forwarded issues auto-type themselves here. Pick the bank and click Send Email to notify via AWS SNS.",
  },
  {
    path: "/export",
    selector: "#live-metrics-box",
    title: "5 / 6 · Exports & Live Telemetry",
    body: "Download Excel, Word, MySQL, or Power BI reports and view real session accuracy & latency metrics.",
  },
  {
    path: "/profile",
    selector: "#vp-enroll-btn",
    title: "6 / 6 · Voice Lock, Camera Agent & ERP",
    body: "Enroll your voiceprint with an accountability password, scan IDs hands-free with the green camera icon, or click Connect ERP for the Chrome extension.",
  },
];

function startQuickTour() {
  sessionStorage.setItem("ph_tour_step", "0");
  location.href = TOUR_STEPS[0].path;
}

function endQuickTour() {
  sessionStorage.removeItem("ph_tour_step");
  ["ph-tour-ring", "ph-tour-card"].forEach((id) => { const el = $(id); if (el) el.remove(); });
}

function nextQuickTourStep() {
  const cur = Number(sessionStorage.getItem("ph_tour_step") || "-1");
  const next = cur + 1;
  if (next >= TOUR_STEPS.length) {
    endQuickTour();
    toast("Quick Tour complete!", "ok");
    return;
  }
  sessionStorage.setItem("ph_tour_step", String(next));
  location.href = TOUR_STEPS[next].path;
}

function maybeRenderQuickTour() {
  const raw = sessionStorage.getItem("ph_tour_step");
  if (raw === null) return;
  const idx = Number(raw);
  const step = TOUR_STEPS[idx];
  if (!step || location.pathname !== step.path) return;

  setTimeout(() => {
    const target = document.querySelector(step.selector) || document.querySelector("main");
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(() => {
      const r = target.getBoundingClientRect();
      const pad = 8;

      let ring = $("ph-tour-ring");
      if (!ring) {
        ring = document.createElement("div");
        ring.id = "ph-tour-ring";
        document.body.appendChild(ring);
      }
      ring.style.cssText = `
        position:fixed;z-index:900;pointer-events:none;
        left:${Math.max(4, r.left - pad)}px;top:${Math.max(4, r.top - pad)}px;
        width:${Math.min(window.innerWidth - 8, r.width + pad * 2)}px;
        height:${Math.min(window.innerHeight - 8, r.height + pad * 2)}px;
        border:2px solid var(--blue);
        box-shadow:0 0 0 9999px rgba(17,19,24,0.48);
        transition:all 260ms cubic-bezier(0.16, 1, 0.3, 1);
      `;

      let card = $("ph-tour-card");
      if (!card) {
        card = document.createElement("div");
        card.id = "ph-tour-card";
        document.body.appendChild(card);
      }
      const cardTop = Math.min(window.innerHeight - 165, Math.max(16, r.bottom + 14));
      const cardLeft = Math.min(window.innerWidth - 340, Math.max(16, r.left));
      card.style.cssText = `
        position:fixed;z-index:901;left:${cardLeft}px;top:${cardTop}px;
        width:min(320px, calc(100vw - 32px));background:#fff;border:2px solid var(--ink);
        padding:14px 16px;box-shadow:0 16px 40px rgba(0,0,0,.22);
        animation:fadeUp 220ms cubic-bezier(0.16, 1, 0.3, 1) both;
      `;
      card.innerHTML = `
        <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--blue);margin-bottom:4px;">${esc(step.title)}</div>
        <div style="font-size:13px;color:var(--ink);line-height:1.5;margin-bottom:12px;">${esc(step.body)}</div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <button class="btn btn-sm" onclick="endQuickTour()">Skip</button>
          <button class="btn btn-sm btn-dark" onclick="nextQuickTourStep()">${idx === TOUR_STEPS.length - 1 ? "Finish" : "Next →"}</button>
        </div>
      `;
    }, 320);
  }, 260);
}
