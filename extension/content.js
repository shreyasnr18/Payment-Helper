(() => {
  if (document.getElementById("ph-ext-launcher")) return;
  const DEFAULT_URL = "https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/";

  let state = { pos: "right", url: DEFAULT_URL };
  const stylePos = (el, pos) => {
    el.style.cssText = "";
    const base = "position:fixed;z-index:2147483646;background:#111318;color:#fff;font-family:Inter,Arial,sans-serif;font-weight:700;font-size:12px;border:1px solid #111318;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:8px;box-shadow:0 4px 16px rgba(0,0,0,.22);";
    if (pos === "left") {
      el.style.cssText = base + "left:16px;bottom:18px;width:44px;height:44px;";
      el.textContent = "FC";
    } else if (pos === "top") {
      el.style.cssText = base + "top:0;left:0;right:0;height:30px;border-left:none;border-right:none;border-top:none;background:#2484c6;";
      el.textContent = "FC  •  Payment Helper (click to open)";
    } else if (pos === "bottom") {
      el.style.cssText = base + "bottom:0;left:0;right:0;height:30px;border-left:none;border-right:none;border-bottom:none;background:#2484c6;";
      el.textContent = "FC  •  Payment Helper (click to open)";
    } else {
      el.style.cssText = base + "right:16px;bottom:18px;width:44px;height:44px;";
      el.textContent = "FC";
    }
  };

  const launcher = document.createElement("button");
  launcher.id = "ph-ext-launcher";
  launcher.title = "Open Payment Helper";
  stylePos(launcher, state.pos);
  document.body.appendChild(launcher);

  let panel = null;
  launcher.addEventListener("click", () => {
    if (panel) { panel.remove(); panel = null; return; }
    panel = document.createElement("div");
    panel.id = "ph-ext-panel";
    panel.style.cssText = "position:fixed;inset:40px 24px 56px;z-index:2147483647;background:#fff;border:2px solid #111318;display:flex;flex-direction:column;box-shadow:0 20px 50px rgba(0,0,0,.28);";
    panel.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:#111318;color:#fff;font-family:Inter,Arial,sans-serif;font-size:12px;">
        <b>Payment Helper — Live ERP Overlay</b>
        <button id="ph-ext-close" style="background:#fff;color:#111318;border:none;padding:3px 10px;font-weight:700;cursor:pointer;">Close</button>
      </div>
      <iframe src="${state.url}" style="flex:1;border:none;width:100%;background:#fff;"></iframe>
    `;
    document.body.appendChild(panel);
    panel.querySelector("#ph-ext-close").onclick = () => { panel.remove(); panel = null; };
  });

  if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
    chrome.storage.local.get(["ph_pos", "ph_url"], (res) => {
      if (res.ph_pos) state.pos = res.ph_pos;
      if (res.ph_url) state.url = res.ph_url;
      stylePos(launcher, state.pos);
    });
    chrome.storage.onChanged.addListener((changes) => {
      if (changes.ph_pos) { state.pos = changes.ph_pos.newValue; stylePos(launcher, state.pos); }
      if (changes.ph_url) { state.url = changes.ph_url.newValue; }
    });
  }
})();
