const CONNECTORS = [
  ["AWS Lambda · S3 · SNS", false],
  ["Gemini Vision AI", false],
  ["Razorpay", false],
  ["Stripe", false],
  ["PayPal", false],
  ["NPCI UPI", false],
  ["RBI Account Aggregator", false],
  ["SBI", true],
  ["HDFC Bank", true],
  ["ICICI Bank", true],
  ["Axis Bank", true],
  ["Kotak Mahindra", true],
  ["PNB", true],
  ["Canara Bank", true],
  ["Bank of Baroda", true],
];

const track = $("connector-track");
if (track) {
  const html = CONNECTORS.map(([name, isBank]) =>
    `<span class="conn-pill ${isBank ? "bank" : ""}"><i></i>${esc(name)}</span>`
  ).join("");
  track.innerHTML = html + html;
}

// Smooth scroll reveal for sections and wired tab rows
const revealObs = new IntersectionObserver(
  (entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        e.target.classList.add("is-visible");
        revealObs.unobserve(e.target);
      }
    });
  },
  { threshold: 0.14 }
);
document.querySelectorAll(".reveal").forEach((el) => revealObs.observe(el));

// Sequential motion-graphic animation for System Design Data Flow
const flowSection = $("flow-chain");
if (flowSection) {
  const flowObs = new IntersectionObserver(
    (entries) => {
      if (!entries[0].isIntersecting) return;
      const steps = Array.from(flowSection.querySelectorAll("[data-step]"));
      steps.sort((a, b) => Number(a.dataset.step) - Number(b.dataset.step));
      steps.forEach((el, idx) => {
        setTimeout(() => el.classList.add("on"), idx * 240);
      });
      flowObs.disconnect();
    },
    { threshold: 0.2 }
  );
  flowObs.observe(flowSection);
}

renderTopbar("home");
