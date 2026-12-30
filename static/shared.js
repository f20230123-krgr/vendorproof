// h() builds elements with text only, so nothing a visitor types can run as code.
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v; else if (k === "value") e.value = v; else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(3).filter(k => k != null && k !== false));
  return e;
}
async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something in the form is missing or too long. Please check it.");
  return data;
}
const when = t => new Date(t).toLocaleString("en-IN", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
function copyButton(label, text) {
  const b = h("button", {class: "tiny", type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; } catch { b.textContent = "Copy failed"; }
    setTimeout(() => b.textContent = label, 1500);
  }}, label);
  return b;
}

const ICONS = {check: "m5 13 4 4L19 7", shop: "M4 10v10h16V10M3 10l2-6h14l2 6zM9 20v-6h6v6", review: "M4 5h11M4 10h7M4 15h5M15 11a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM18 18l3 3", arrow: "M5 12h14M13 6l6 6-6 6", home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01", people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-4 3-6 6-6s6 2 6 6M16 4.5a3.5 3.5 0 0 1 0 6.500M18 14.500c2 .8 3 2.800 3 5.500", plus: "M12 5v14M5 12h14", swap: "M4 8h15l-4-4M20 16H5l4 4", play: "M7 4l12 8-12 8z", file: "M6 3h8l4 4v14H6zM14 3v4h4", mark: "M4 4h16v16H4zM8 12.500l3 3 5.500-6.500"};
function icon(name) {
  const NS = "http://www.w3.org/2000/svg", s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", ICONS[name]); s.append(p); return s;
}
const logo = () => h("a", {class: "logo", href: "/"}, icon("mark"), "VendorProof");
let toastTimer;
function toast(text, link) {
  document.querySelector(".toast")?.remove(); clearTimeout(toastTimer);
  document.body.append(h("div", {class: "toast", role: "status"}, text, link)); toastTimer = setTimeout(() => document.querySelector(".toast")?.remove(), 6000);
}
const wait = ms => new Promise(r => setTimeout(r, ms));
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
