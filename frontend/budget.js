// Spending-limit popup: Continue / Pause / Stop
const box = document.createElement("div");
box.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:9999;max-width:360px;display:flex;flex-direction:column;gap:8px";
document.body.append(box);
const told = new Set();
let shown = "";
if ("Notification" in window && Notification.permission === "default")
  document.addEventListener("click", () => Notification.requestPermission(), { once: true });

async function poll() {
  try {
    const jobs = (await (await fetch("/api/jobs")).json()).filter((j) => j.budget?.waiting);
    const key = JSON.stringify(jobs.map((j) => [j.id, j.budget]));
    if (key !== shown) {
      shown = key;
      box.replaceChildren(...jobs.map(card));
    }
    for (const j of jobs) {
      const k = j.id + j.budget.limit_inr;
      if (told.has(k)) continue;
      told.add(k);
      if (window.Notification?.permission === "granted")
        new Notification("Spending limit reached", { body: `${j.filename}: ₹${j.budget.spent_inr} used. Choose Continue, Pause or Stop.` });
    }
  } catch { /* server not reachable: try again */ }
  setTimeout(poll, 2000);
}

function card(j) {
  const el = document.createElement("div");
  el.setAttribute("role", "alertdialog");
  el.style.cssText = "background:#fff;color:#111;border:2px solid #c2410c;border-radius:10px;padding:14px;box-shadow:0 6px 24px #0004";
  const p = document.createElement("p");
  p.textContent = `${j.filename}: about ₹${j.budget.spent_inr} used. ` +
    (j.budget.paused ? "Paused. Continue when you are ready." : "Limit reached. What should I do?");
  el.append(p);
  for (const [action, label] of [["continue", "Continue"], ["pause", "Pause"], ["stop", "Stop"]]) {
    if (action === "pause" && j.budget.paused) continue;
    const b = document.createElement("button");
    b.textContent = label;
    b.style.cssText = "margin:8px 8px 0 0;padding:6px 14px;cursor:pointer";
    b.onclick = () => fetch(`/api/jobs/${j.id}/budget/${action}`, { method: "POST" });
    el.append(b);
  }
  return el;
}
poll();
