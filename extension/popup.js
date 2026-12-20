const DEFAULT_URL = "https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/";
const buttons = Array.from(document.querySelectorAll("button[data-pos]"));
const urlInput = document.getElementById("ph-url");

function highlight(pos) {
  buttons.forEach((b) => b.classList.toggle("active", b.dataset.pos === pos));
}

chrome.storage.local.get(["ph_pos", "ph_url"], (res) => {
  highlight(res.ph_pos || "right");
  urlInput.value = res.ph_url || DEFAULT_URL;
});

buttons.forEach((b) => {
  b.addEventListener("click", () => {
    chrome.storage.local.set({ ph_pos: b.dataset.pos });
    highlight(b.dataset.pos);
  });
});

urlInput.addEventListener("change", () => {
  chrome.storage.local.set({ ph_url: urlInput.value.trim() || DEFAULT_URL });
});
