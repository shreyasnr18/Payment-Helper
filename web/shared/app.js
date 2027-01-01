const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg) {
  let box = $("toasts");
  if (!box) {
    box = document.createElement("div");
    box.id = "toasts";
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3000);
}

async function api(path, body) {
  const opts = body !== undefined
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const r = await fetch(path, opts);
  const data = await r.json();
  return { status: r.status, data };
}

function copyText(text, label = "Copied to clipboard") {
  navigator.clipboard.writeText(text);
  toast(label);
}

function initScrollMotion() {
  const items = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window)) {
    items.forEach((el) => el.classList.add("in-view"));
    return;
  }
  const io = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add("in-view");
        io.unobserve(entry.target);
      }
    });
  }, { threshold: 0.1 });
  items.forEach((el) => io.observe(el));
}

function renderSiteChrome(activeKey) {
  const target = $("shared-topbar");
  if (target) {
    const links = [
      ["/", "Overview", "home"],
      ["/solutions", "How It Works", "solutions"],
      ["/track", "Track Payment", "track"],
      ["/security", "Security", "security"],
    ];
    target.outerHTML = `
      <header class="site-header">
        <div class="header-inner">
          <a class="wordmark" href="/">Payment Helper</a>
          <nav class="nav-bar">
            ${links.map(([href, label, key]) => `<a class="nav-item ${activeKey === key ? "active" : ""}" href="${href}">${label}</a>`).join("")}
          </nav>
          <div>
            ${activeKey === "install" ? `<span class="pill-tag pt-info">Desktop Release</span>` : `<a class="btn btn-primary btn-sm" href="/install">Get Recovery Model</a>`}
          </div>
        </div>
      </header>
    `;
  }

  const foot = document.createElement("footer");
  foot.className = "site-footer";
  foot.innerHTML = `
    <div class="footer-inner">
      <span>© 2026 Payment Helper. Institutional payment recovery and campus portal bridge.</span>
      <span>Operated privately via Desktop Console and MCP</span>
    </div>
  `;
  document.body.appendChild(foot);
  requestAnimationFrame(initScrollMotion);
}
