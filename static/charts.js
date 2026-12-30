const COLORS = {approved: ["Approved", "var(--okmark)"], checker: ["Needs finance", "var(--holdmark)"], vendor: ["Waiting for vendor", "var(--waitmark)"], rejected: ["Rejected", "var(--badmark)"]};
const dayKey = d => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
const dayName = d => d.toLocaleDateString("en-IN", {day: "numeric", month: "short"});
function svg(tag, props, ...kids) { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in props) e.setAttribute(k, props[k]); e.append(...kids); return e; }
function tip(text, e) {
  const t = document.getElementById("tip"); t.hidden = !text; if (!text) return;
  t.textContent = text; const r = e.target.getBoundingClientRect();
  t.style.left = Math.min(innerWidth - t.offsetWidth - 8, r.left + r.width / 2 + 10) + "px"; t.style.top = Math.max(8, r.top - 6) + "px";
}
// Applications received per day, stacked by where they stand now.
function dayChart(cases, kind) {
  const days = Array.from({length: 30}, (_, i) => { const d = new Date(); d.setDate(d.getDate() - 29 + i); return {d, n: {approved: 0, checker: 0, vendor: 0, rejected: 0}}; });
  const at = Object.fromEntries(days.map(x => [dayKey(x.d), x]));
  for (const c of cases) { const x = at[dayKey(new Date(c.created))]; if (x && kind(c) in x.n) x.n[kind(c)]++; }
  const total = x => Object.values(x.n).reduce((a, b) => a + b, 0), top = Math.max(4, ...days.map(total)), step = Math.ceil(top / 4), max = step * Math.ceil(top / step);
  const W = 640, H = 270, L = 26, B = 24, y = v => H - B - v / max * (H - B - 10), slot = (W - L) / 30, bw = Math.min(16, slot - 4);
  const s = svg("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Applications received each day, by result", preserveAspectRatio: "none"});
  for (let v = 0; v <= max; v += step) { s.append(svg("line", {x1: L, x2: W, y1: y(v), y2: y(v), stroke: "var(--line)"})); const t = svg("text", {x: L - 8, y: y(v) + 4, "text-anchor": "end"}); t.textContent = v; s.append(t); }
  days.forEach((x, i) => {
    const left = L + i * slot; let base = 0;
    for (const k in COLORS) if (x.n[k]) { const h1 = y(base) - y(base + x.n[k]) - (base ? 2 : 0); s.append(svg("rect", {x: left + (slot - bw) / 2, y: y(base + x.n[k]), width: bw, height: h1, rx: 2, fill: COLORS[k][1]})); base += x.n[k]; }
    if (i % 7 === 4) { const t = svg("text", {x: left + slot / 2, y: H - 6, "text-anchor": "middle"}); t.textContent = dayName(x.d); s.append(t); }
    const text = dayName(x.d) + (base ? Object.keys(COLORS).filter(k => x.n[k]).map(k => `\n${COLORS[k][0]}: ${x.n[k]}`).join("") : "\nNo applications");
    const hit = svg("rect", {class: "hit", x: left, y: 0, width: slot, height: H - B, ...(base ? {tabindex: 0, role: "link", "aria-label": text} : {})}); if (base) { const go = () => { tip(""); listLink("day", dayKey(x.d)); }; hit.style.cursor = "pointer"; hit.addEventListener("click", go); hit.addEventListener("keydown", e => e.key === "Enter" && go()); } hit.addEventListener("mousemove", e => tip(text, e)); hit.addEventListener("mouseleave", () => tip("")); s.append(hit);
  });
  s.removeAttribute("preserveAspectRatio");
  const table = h("div", {class: "scroll", hidden: true, style: "max-height:240px;overflow:auto"}, h("table", {}, h("thead", {}, h("tr", {}, ["Day", ...Object.values(COLORS).map(c => c[0])].map(t => h("th", {}, t)))),
    h("tbody", {}, days.filter(total).map(x => h("tr", {}, h("td", {}, h("a", {href: "#all/day/" + dayKey(x.d)}, dayName(x.d))), Object.keys(COLORS).map(k => h("td", {}, String(x.n[k]))))))));
  const plot = h("div", {}, h("div", {class: "legend"}, Object.entries(COLORS).map(([k, [t, c]]) => h("a", {href: "#all/status/" + k, style: "--c:" + c}, t))), s);
  const swap = h("button", {class: "tiny", onclick: () => { table.hidden = !table.hidden; plot.hidden = !table.hidden; swap.textContent = table.hidden ? "Show table" : "Show chart"; }}, "Show table");
  return h("div", {class: "card"}, h("div", {class: "row", style: "margin-bottom:10px"}, h("h2", {class: "grow"}, "Applications in the last 30 days"), swap), plot, table);
}
function barList(rows, color, empty, open) {
  const max = Math.max(1, ...rows.map(r => r[1]));
  return rows.length ? h("div", {class: "bars"}, rows.map(([t, n]) => h("button", {onclick: () => open(t)}, h("div", {class: "t"}, h("span", {}, t), h("b", {}, String(n))), h("div", {class: "b", style: `--c:${color};width:${n / max * 100}%`})))) : h("p", {class: "soft"}, empty);
}
