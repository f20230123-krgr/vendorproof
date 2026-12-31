const main = document.getElementById("main"), side = document.getElementById("side");
const RANK = ["pass", "info", "fix", "hold", "reject"], WORDS = {pass: "Pass", info: "Note", fix: "Fix", hold: "Check", reject: "Stop"};
const SOURCE = {"simulated": "simulated lookup", "real data": "real bank branch list", "vendor list": "our vendor list", "document": "uploaded document"};
const LABEL = {running: "Checking", checker: "Needs finance", vendor: "Waiting for vendor", approved: "Approved", rejected: "Rejected"};
const PHASE = {terms: "terms to send", terms_sent: "terms with vendor", training: "getting started", active: "active"};
const me = "Asha Nair";  // demo sign-in: one finance person
let data, drawn = "", caseDrawn = "", notice = "", filters = {q: "", status: "", risk: ""}, timer;

const kind = c => c.status === "pending" ? c.waiting_on : c.status;
const pill = c => h("span", {class: "pill " + kind(c)}, c.phase ? "Approved, " + PHASE[c.phase] : LABEL[kind(c)]);
const demo = c => c.demo && h("span", {class: "demo"}, "Demo record");
const rupees = n => "Rs " + n.toLocaleString("en-IN");
const nice = d => new Date(d + "T00:00").toLocaleDateString("en-IN", {day: "numeric", month: "long", year: "numeric"});
const waited = c => (Date.now() - new Date(c.updated)) / 864e5;
const waitText = c => { const d = Math.floor(waited(c)); return d ? `${d} day${d > 1 ? "s" : ""}` : "today"; };
// Any row with a link inside opens that link wherever it is clicked. Column titles sort.
const table = (head, body) => {
  const tb = h("tbody", {}, body);
  tb.addEventListener("click", e => { if (e.target.closest("a,button,input") || getSelection().toString()) return; const a = e.target.closest("tr")?.querySelector("a"); a && a.click(); });
  for (const r of tb.children) if (r.querySelector("a")) r.classList.add("go");
  const sort = i => { const rows = [...tb.children], v = r => { const c = r.children[i], t = c.dataset.v ?? c.textContent.trim(); return t === "" || t === "-" ? -Infinity : isNaN(parseFloat(t)) ? t.toLowerCase() : parseFloat(t); }, up = tb.dataset.by !== i + "up"; rows.sort((a, b) => { const x = v(a), y = v(b); return (x > y ? 1 : x < y ? -1 : 0) * (up ? 1 : -1); }); tb.dataset.by = i + (up ? "up" : ""); tb.append(...rows); };
  return h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, head.map((x, i) => h("th", {}, x && body.length > 1 ? h("button", {class: "sort", title: "Sort by " + x.toLowerCase(), onclick: () => sort(i)}, x) : x)))), tb));
};
// Turns "V-1001" inside any sentence into a link to that vendor.
const linked = t => String(t).split(/(V-\d{4,})/).map(p => /^V-\d{4,}$/.test(p) && data.vendors.some(v => v.id === p) ? h("a", {href: "#" + p}, p) : p);
const isAuto = c => c.status !== "running" && !c.person && kind(c) !== "checker", isFirst = c => c.status !== "running" && c.attempt === 1 && kind(c) !== "vendor";
// Lists that open from a number, a bar or a reason, such as #all/reason/IFSC. They live in the address, so the back button works.
const GROUPS = {stopped: ["Stopped or held", c => c.status === "rejected" || kind(c) === "checker"], auto: ["Settled without a person", isAuto], first: ["Right on the first try", isFirst]};
function only(page) {
  const [, by, ...rest] = page.split("/"), value = decodeURIComponent(rest.join("/"));
  if (by === "reason") return ["Caught: " + value, c => c.reasons.includes(value)];
  if (by === "day") return ["Received on " + dayName(new Date(...value.split("-").map(Number))), c => dayKey(new Date(c.created)) === value];
  if (by === "status") return [LABEL[value], c => kind(c) === value];
  return GROUPS[by] || null;
}
const listLink = (by, value) => { location.hash = `all/${by}/${encodeURIComponent(value)}`; };
const why = c => c.status === "running" ? "Checking now" : c.reasons.length ? c.reasons[0] + (c.reasons.length > 1 ? ` and ${c.reasons.length - 1} more` : "") : "All checks passed";

const mineToDo = () => data.cases.filter(c => kind(c) === "checker" || c.phase === "terms").sort((a, b) => waited(b) - waited(a));
let group = "";
const queueNow = () => mineToDo().filter(c => !group || topic(c) === group);
const topic = c => c.phase ? "Terms" : /bank|account/i.test(c.reasons[0] || "") ? "Bank" : /gst/i.test(c.reasons[0] || "") ? "GST" : /risk/i.test(c.reasons[0] || "") ? "Risk" : "Other";
async function refresh() {
  clearTimeout(timer);
  const page = location.hash.slice(1);
  try {
    data = await api("work");
    const inQueue = page.split("/")[0] === "queue", id = +page || (inQueue ? +page.split("/")[1] || (queueNow()[0] || {}).id : 0);
    const now = JSON.stringify([page, data, group]);
    if (now !== drawn) { drawn = now; sidebar(page); if (inQueue) queuePage(id); else if (!+page) { caseDrawn = ""; show(page); } }
    if (id) {  // the open case is redrawn only when that case changes, so a half-written decision is never wiped
      const c = await api("cases/" + id).catch(() => null);
      if (location.hash.slice(1) !== page) return;
      const text = JSON.stringify(c);
      if (text !== caseDrawn) { caseDrawn = text; const box = inQueue ? document.getElementById("open") : main; c ? casePage(c, box, inQueue) : box.replaceChildren(h("h1", {}, "Case not found")); }
    }
  } catch (e) { console.warn(e); /* the next try will catch up */ }
  clearTimeout(timer);
  timer = setTimeout(refresh, data && data.cases.some(c => c.status === "running") ? 250 : 900);
}
function show(page) {
  if (page === "request") { if (main.dataset.page !== "request") requestPage(); main.dataset.page = "request"; return requestList(); }
  const typing = main.dataset.page === page && main.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
  if (typing) return;
  main.dataset.page = page;
  page.split("/")[0] === "all" ? allPage(page) : page === "vendors" ? vendorsPage() : page.startsWith("V-") ? vendorPage(data.vendors.find(v => v.id === page)) : dashboard();
}
function sidebar(page) {
  const link = (id, i, text, n) => h("a", {href: "#" + id, class: id === page.split("/")[0] || (id === "vendors" && page.startsWith("V-")) || (id === "all" && +page) ? "on" : null}, h("span", {class: "row"}, icon(i), text), n ? h("i", {}, String(n)) : null);
  side.replaceChildren(logo(), h("nav", {}, link("", "home", "Dashboard"), link("queue", "review", "Review queue", mineToDo().length), link("all", "list", "Applications"), link("vendors", "people", "Vendors", data.vendors.filter(v => v.alerts.length).length), link("request", "plus", "Request a vendor")),
    h("div", {class: "me"}, h("div", {}, h("strong", {}, me), h("p", {}, "Finance team")), h("p", {}, data.ai ? "AI reading is on." : "AI reading is off. Photos go to a person."), themePicker(), h("a", {href: "/", class: "row"}, icon("swap"), "Switch side")));
}

function dashboard() {
  const cs = data.cases, settled = cs.filter(c => c.status !== "running"), pct = n => settled.length ? Math.round(n / settled.length * 100) + "%" : "-";
  const auto = settled.filter(isAuto).length, first = settled.filter(isFirst).length;
  const stopped = cs.filter(c => c.status === "rejected" || kind(c) === "checker"), waiting = cs.filter(c => kind(c) === "checker").sort((a, b) => waited(b) - waited(a));
  const reasons = {}; cs.forEach(c => new Set(c.reasons).forEach(r => { reasons[r] = (reasons[r] || 0) + 1; }));
  const num = (label, n, note, to) => h("a", {href: "#" + to}, h("span", {class: "small"}, label), h("b", {}, n), h("span", {class: "small soft"}, note));
  const alerts = data.vendors.filter(v => v.alerts.length);
  main.replaceChildren(h("div", {class: "gap"},
    h("div", {class: "row"}, h("div", {class: "grow"}, h("h1", {}, waiting.length ? `${waiting.length} vendor${waiting.length > 1 ? "s need" : " needs"} your decision` : "Nothing is waiting for you"), h("p", {class: "soft"}, `${cs.length} applications, ${cs.filter(c => c.demo).length} of them demo records.`)),
      h("button", {onclick: async e => { e.target.disabled = true; e.target.textContent = "Resetting"; await api("reset", {}); drawn = ""; await refresh(); toast("Demo data is back to the start."); }}, "Reset demo data"), h("a", {class: "btn main", href: "#queue"}, "Open the queue")),
    h("div", {class: "nums"}, num("Yearly spend with stopped or held vendors", rupees(stopped.reduce((a, c) => a + c.spend, 0)), `${stopped.length} vendors, none of them can be paid`, "all/stopped"), num("Settled without a person", pct(auto), "approved, rejected or sent back", "all/auto"),
      num("Right on the first try", pct(first), "no corrections needed", "all/first"), num("Active vendors", String(data.vendors.filter(v => v.status === "Active").length), `${alerts.length} need attention`, "vendors")),
    h("div", {class: "charts"}, dayChart(cs, kind), h("div", {class: "card"}, h("h2", {}, "What the checks caught"), barList(Object.entries(reasons).sort((a, b) => b[1] - a[1]).slice(0, 6), "var(--brand)", "Nothing yet.", r => listLink("reason", r)))),
    h("div", {class: "charts"}, h("div", {class: "card"}, h("h2", {}, "Waiting longest for a decision"), waiting.length ? table(["Company", "Why", "Waiting"], waiting.slice(0, 5).map(c => h("tr", {}, h("td", {}, h("a", {href: "#queue/" + c.id}, c.name), demo(c)), h("td", {}, why(c)), h("td", {"data-v": waited(c)}, waitText(c))))) : h("p", {class: "soft"}, "Nothing is waiting.")),
      h("div", {class: "card"}, h("h2", {}, "Approved vendors that need attention"), alerts.length ? h("div", {class: "links"}, alerts.slice(0, 5).map(v => h("a", {href: "#" + v.id}, h("b", {}, v.legal_name), h("span", {class: "small soft"}, v.alerts.join(". "))))) : h("p", {class: "soft"}, "All vendors are in order.")))));
}
function queuePage(id) {
  const all = mineToDo(), list = queueNow(), old = document.getElementById("open"), groups = [...new Set(all.map(topic))];
  const pane = h("div", {class: "pane"}, h("h1", {}, "Review queue"), h("div", {class: "chips"}, h("button", {"aria-pressed": String(!group), onclick: () => { group = ""; location.hash = "queue"; refresh(); }}, `All ${all.length}`), groups.map(g => h("button", {"aria-pressed": String(g === group), onclick: () => { group = g; location.hash = "queue"; refresh(); }}, `${g} ${all.filter(c => topic(c) === g).length}`))),
    h("div", {class: "queue"}, list.map(c => h("a", {href: "#queue/" + c.id, "aria-current": c.id === id ? "true" : null}, h("strong", {}, c.name.replace(/ Private Limited$/, "")), h("span", {class: "small soft"}, waitText(c)), h("span", {class: "small soft"}, c.phase ? "Approved, terms to send" : why(c))))),
    !list.length && h("p", {class: "soft", style: "padding:10px"}, "Nothing is waiting for you."));
  main.dataset.page = "queue";
  if (old) return old.previousSibling.replaceWith(pane);
  caseDrawn = "";
  main.replaceChildren(h("div", {class: "desk"}, pane, h("div", {id: "open"}, !id && h("div", {class: "card"}, h("h2", {}, "All caught up"), h("p", {class: "soft"}, "New cases appear here the moment the rules cannot settle them."), h("a", {class: "btn main", href: "/vendor?case=shared_bank", style: "margin-top:14px"}, "Create a demo case")))));
}
function allPage(page) {
  const cut = only(page);
  const body = h("div");
  const draw = () => {
    const rows = data.cases.filter(c => (!cut || cut[1](c)) && c.name.toLowerCase().includes(filters.q.toLowerCase()) && (!filters.status || kind(c) === filters.status) && (!filters.risk || c.risk === filters.risk));
    body.replaceChildren(rows.length ? table(["Company", "Status", "Main reason", "Risk", "Tries", "Received"], rows.map(c => h("tr", {}, h("td", {}, h("a", {href: "#" + c.id}, c.name), demo(c)), h("td", {}, pill(c)), h("td", {}, why(c)), h("td", {}, c.risk), h("td", {}, String(c.attempt)), h("td", {"data-v": +new Date(c.created)}, when(c.created))))) : h("p", {class: "soft"}, "No applications match."));
  };
  const pick = (key, label, options) => { const s = h("select", {"aria-label": label, onchange: e => { filters[key] = e.target.value; draw(); }}, h("option", {value: ""}, label), options.map(([v, t]) => h("option", {value: v}, t))); s.value = filters[key]; return s; };
  main.replaceChildren(h("div", {class: "gap"}, h("div", {}, h("h1", {}, "Applications"), h("p", {class: "soft"}, "Every run, its status and why. Click a row to open it, or a column title to sort.")),
    h("div", {class: "chips"}, [["", "All"], ...Object.entries(GROUPS).map(([k, g]) => ["/" + k, g[0]])].map(([k, t]) => h("a", {class: "btn", href: "#all" + k, "aria-pressed": String(page === "all" + k)}, t)), cut && !GROUPS[page.split("/")[1]] && h("a", {class: "btn", href: "#all", "aria-pressed": "true", title: "Remove this filter"}, cut[0] + "  \u00d7")),
    h("div", {class: "card"}, h("div", {class: "filters"}, h("input", {"aria-label": "Search by company", placeholder: "Search by company", value: filters.q, oninput: e => { filters.q = e.target.value; draw(); }}), pick("status", "All statuses", Object.entries(LABEL)), pick("risk", "All risk levels", [["Low", "Low risk"], ["High", "High risk"]])), body)));
  draw();
}

// A finding about a document points at the exact value on it when clicked.
const finding = (r, point) => { const at = point && spot(r); return h("div", {class: "finding" + (at ? " go" : ""), onclick: at ? e => !e.target.closest("a") && point(...at) : null},
  h("span", {class: "pill " + r.result}, WORDS[r.result]), h("div", {}, at ? h("button", {class: "quick plainlink", title: "Show it on the document"}, r.name) : h("strong", {}, r.name), h("p", {class: "small"}, linked(r.detail), SOURCE[r.source] && h("span", {class: "src"}, `(${SOURCE[r.source]})`)))); };
function pipeline(c, pick) {
  const steps = c.stages.map(s => [s.name, s.state === "skipped" ? "Skipped until corrected" : s.state === "running" ? "Checking now" : s.state === "waiting" ? s.question : `${s.results.filter(r => ["pass", "info"].includes(r.result)).length} of ${s.results.length} fine`,
    s.state === "done" ? s.results.reduce((w, r) => RANK.indexOf(r.result) > RANK.indexOf(w) ? r.result : w, "pass").replace("info", "pass") : s.state === "running" ? "running" : ""]);
  steps.push(["Decision", c.status === "running" ? "The strictest finding wins" : LABEL[kind(c)], c.status === "running" ? "" : kind(c)]);
  return h("div", {class: "pipe checks"}, steps.map(([a, b, k], i) => h("button", {class: k, onclick: () => pick(i)}, a, h("small", {}, b))));
}
function proofCard(c) {
  const kinds = Object.keys(c.views); if (!kinds.length) return {};
  const blamed = c.stages.flatMap(s => s.results).filter(r => ["reject", "hold", "fix"].includes(r.result)).sort((a, b) => RANK.indexOf(b.result) - RANK.indexOf(a.result)).map(spot).filter(x => x && kinds.includes(x[0]));
  const docs = Object.fromEntries(kinds.map(k => [k, {src: c.views[k].file ? `/api/cases/${c.id}/files/${k}/page.png?v=${c.token}${c.attempt}` : "", facts: c.views[k].facts, off: c.views[k].type !== k || c.views[k].facts.some(f => f.same === false) || blamed.some(b => b[0] === k)}]));
  const box = h("div"), tell = k => { const v = c.views[k]; return (v.type !== k ? (v.type ? `This is a ${DOC[v.type]}, not a ${DOC[k]}. ` : v.why === "other" ? `This does not look like a ${DOC[k]}. Open it and compare it by eye. ` : v.looks ? `This looks like ${v.looks}, not a ${DOC[k]}. ` : `${["blurry", "dark", "cut", "locked", "broken"].includes(v.why) ? v.problem : "No text could be read here."} Compare it with the form by eye. `) : "") + (v.reader === "AI" ? "Read by AI. " : "") + (v.file ? "" : "Demo record: only the details were kept, not the file."); };
  const stage = docStage(docs, {front: (blamed[0] || [])[0], onpick: under, note: k => tell(k)});
  function under() {
    const k = stage.now, rows = valueRows(c.compare, c.views[k], stage);
    box.replaceChildren(...(rows ? [h("div", {class: "vals"}, rows)] : []),
      h("p", {class: "small soft", style: "margin-top:10px"}, "Green matches the vendor's details. Red does not. Bank and GST answers are simulated. ", c.views[k].file && h("a", {href: `/api/cases/${c.id}/files/${k}`, target: "_blank", rel: "noopener"}, "Open the file")));
  }
  stage.el.addEventListener("click", () => under()); under();
  return {el: h("div", {class: "proofs"}, stage.el, box), point: (k, key) => { stage.show(k, key); under(); stage.el.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); }, scan: stage.scan};
}
function decision(c, inQueue) {
  let action = "approve";
  const reason = h("textarea", {rows: "2", id: "why"}), ask = h("textarea", {rows: "2", id: "ask"}), err = h("p", {class: "err", role: "alert", style: "margin-top:10px"}), words = {approve: "Approve vendor", reject: "Reject vendor", ask: "Send request"};
  const askBox = h("label", {hidden: true, style: "margin-top:12px"}, "What should the vendor send?", ask);
  const send = h("button", {class: "main", style: "margin-top:14px;width:100%", onclick: async () => {
    if (reason.value.trim().length < 10) { err.textContent = "Add a reason of at least 10 characters."; return; }
    send.disabled = true;
    try {
      const next = queueNow().find(x => x.id !== c.id);
      const done = await api(`cases/${c.id}/review`, {action, checker: me, reason: reason.value, ask: ask.value});
      const moving = inQueue && done.phase !== "terms";
      toast(`${c.form.legal_name}: ${{approve: "approved", reject: "rejected", ask: "sent back to the vendor"}[action]}.`, moving ? h("a", {href: "#" + c.id}, "Open it")
        : h("a", {href: "#" + c.id, onclick: e => { e.preventDefault(); const m = document.getElementById("message"); if (m) { m.open = true; m.scrollIntoView({block: "center", behavior: calm ? "auto" : "smooth"}); } }}, "See the message"));  // already on this case, so show what the vendor was sent
      if (moving) location.hash = next ? "queue/" + next.id : "queue"; else refresh();
    } catch (x) { err.textContent = x.message; send.disabled = false; }
  }}, words[action]);
  return h("div", {class: "card"}, h("h2", {}, "Your decision"),
    h("fieldset", {class: "choice"}, [["approve", "Approve"], ["reject", "Reject"], ["ask", "Ask vendor"]].map(([k, l]) => h("label", {}, h("input", {type: "radio", name: "action", value: k, checked: k === action, onchange: () => { action = k; askBox.hidden = k !== "ask"; send.textContent = words[k]; }}), l))),
    h("label", {}, "Reason (saved, never shown to the vendor)", reason), h("div", {class: "chips", style: "margin-top:8px"}, ["Confirmed by phone with the vendor", "Same business group, proof on file", "Details belong to another company"].map(t => h("button", {type: "button", onclick: () => { reason.value = t + "."; reason.focus(); }}, t))), askBox, err, send, h("p", {class: "small soft", style: "margin-top:8px"}, `Saved under ${me}.`),
    h("details", {style: "margin-top:12px"}, h("summary", {class: "small"}, "Look the company up yourself"),
      h("div", {class: "row", style: "margin-top:10px"}, copyButton("Copy GSTIN", c.form.gstin), h("a", {href: "https://services.gst.gov.in/services/searchtp", target: "_blank", rel: "noopener"}, "GST portal")),
      h("div", {class: "row", style: "margin-top:8px"}, copyButton("Copy company name", c.form.legal_name), h("a", {href: "https://www.mca.gov.in/", target: "_blank", rel: "noopener"}, "MCA site"))));
}
function termsForm(c) {
  const box = {}, t = c.terms, input = (k, label, type) => h("label", {style: "margin-top:12px"}, label, box[k] = h("input", {type: type || "text", value: String(t[k])})), err = h("p", {class: "err", role: "alert", style: "margin-top:10px"});
  return h("div", {class: "card"}, h("h2", {}, "Terms to send"), c.terms_note && h("p", {class: "small"}, h("strong", {}, "The vendor asked: "), c.terms_note),
    input("price", "Price"), input("payment_days", "Pay within (days)", "number"), input("delivery", "Delivery"), input("service", "Service level"), input("months", "Length (months)", "number"), err,
    h("button", {class: "main", style: "margin-top:16px;width:100%", onclick: async () => { try { await api(`cases/${c.id}/terms`, {price: box.price.value, payment_days: +box.payment_days.value, delivery: box.delivery.value, service: box.service.value, months: +box.months.value}); refresh(); } catch { err.textContent = "Fill in every box. Payment can be 0 to 120 days and length 1 to 60 months."; } }}, "Send terms"));
}
// Two or three plain lines on top of a held case. It explains what the checks found and never says what to decide.
const briefs = {};
function briefCard(c) {
  const key = c.id + "/" + c.token + c.attempt, box = h("div", {class: "card", id: "brief", "aria-live": "polite"});
  const draw = b => box.replaceChildren(h("h2", {}, "In short"), h("p", {}, linked(b.summary)), h("h3", {}, "You could ask the vendor"), h("p", {}, b.question),
    h("div", {class: "row", style: "margin-top:12px"}, h("button", {onclick: () => {
      document.querySelector("#decide input[value=ask]").click();
      document.getElementById("ask").value = b.question;
      const why = document.getElementById("why"); if (!why.value.trim()) why.value = "Need one more document before deciding.";
      document.getElementById("decide").scrollIntoView({block: "center", behavior: calm ? "auto" : "smooth"});
    }}, "Use this message"), h("span", {class: "small soft grow"}, b.writer === "AI" ? "Written by AI from the checks. You decide." : "Taken from the checks. You decide.")));
  draw(briefs[key] || c.brief);  // the plain version shows at once, and the AI's version replaces it when it is ready
  if (!briefs[key] && data.ai) api(`cases/${c.id}/brief`, {}).then(b => { if (b.writer === "AI") { briefs[key] = b; draw(b); } }).catch(() => {});
  return box;
}
let lastRun = "";
function casePage(c, box, inQueue) {
  if (!inQueue) main.dataset.page = "case";
  const found = c.stages.flatMap(s => s.results).filter(r => !["pass", "info"].includes(r.result)).sort((a, b) => RANK.indexOf(b.result) - RANK.indexOf(a.result)), k = kind(c), proof = proofCard(c);
  const checks = h("details", {class: "card", id: "checks", open: c.status === "running"}, h("summary", {}, "Every check"), c.stages.filter(s => s.results.length).map((s, i) => h("div", {style: "margin-top:18px", "data-stage": i}, h("h2", {}, s.name), s.results.map(r => finding(r, proof.point)))));
  const pick = i => { if (i === 4) return (document.getElementById("decide") || checks).scrollIntoView({block: "center", behavior: "smooth"}); checks.open = true; (checks.querySelector(`[data-stage="${i}"]`) || checks).scrollIntoView({block: "start", behavior: "smooth"}); };
  box.replaceChildren(h("div", {class: "gap"},
    h("div", {class: "row"}, h("div", {class: "grow"}, h("h1", {}, c.form.legal_name || "No company name"), h("div", {class: "row"}, pill(c), h("span", {class: "soft"}, `Application ${c.id}, try ${c.attempt}, ${c.risk.toLowerCase()} risk`), demo(c))), c.vendor_id && h("a", {class: "btn", href: "#" + c.vendor_id}, "Vendor record " + c.vendor_id), inQueue && h("a", {class: "btn", href: "#" + c.id}, "Full page")),
    pipeline(c, pick),
    h("div", {class: "work"},
      h("div", {class: "gap"}, proof.el, checks),
      h("div", {class: "gap"}, k === "checker" && briefCard(c), found.length > 0 && h("div", {class: "card"}, h("h2", {}, k === "checker" ? "Why it was held" : k === "vendor" ? "What the vendor must fix" : "What the checks found"), found.map(r => finding(r, proof.point))),
        k === "checker" && h("div", {id: "decide"}, decision(c, inQueue)), c.phase === "terms" && h("div", {id: "decide"}, termsForm(c)),
        c.changes.length > 0 && h("div", {class: "card"}, h("h2", {}, "What changed since the last try"), c.changes.map(x => h("div", {class: "change"}, h("span", {class: "small soft"}, x.label), h("p", {}, h("s", {}, x.old || "empty"), h("b", {}, x.new || "empty"))))),
        c.request ? h("div", {class: "card"}, h("h2", {}, "Who asked for this vendor"), h("p", {}, c.request.need), h("p", {class: "small soft"}, `${c.request.owner}, ${c.request.department}. ${rupees(c.request.spend)} a year.`)) : null,
        c.message && h("details", {class: "card", id: "message", open: k === "vendor"}, h("summary", {}, "Message to the vendor"), h("pre", {style: "margin-top:12px"}, c.message.text), h("div", {class: "row", style: "margin-top:12px"}, h("a", {class: "btn tiny", href: "/vendor#" + c.token}, "See it as the vendor"), h("span", {class: "small soft"}, `Shown on their page, not emailed. Written by ${c.message.writer === "AI" ? "AI" : "a template"}.`))),
        h("details", {class: "card", open: k !== "checker"}, h("summary", {}, "History"), h("ul", {class: "hist", style: "margin-top:12px"}, c.history.map(e => h("li", {}, h("strong", {}, e.who), h("span", {class: "src"}, when(e.at)), h("p", {class: "small"}, linked(e.what))))))))));
  const run = c.id + "/" + c.attempt;  // scan once per case, not on every redraw
  if (run !== lastRun) { lastRun = run; proof.scan && proof.scan(); }
}

const vpill = v => h("span", {class: "pill " + ({Active: "approved", Paused: "rejected"}[v.status] || "vendor")}, v.status), pctOr = n => n == null ? "-" : n + "%";
const meter = n => n == null ? "-" : h("span", {class: "meter"}, h("i", {style: `width:${n * .6}px`, class: n < 80 ? "low" : null}), n + "%");
function vendorsPage() {
  const vs = [...data.vendors].sort((a, b) => b.alerts.length - a.alerts.length);
  main.replaceChildren(h("div", {class: "gap"}, h("div", {class: "row"}, h("div", {class: "grow"}, h("h1", {}, "Vendors"), h("p", {class: "soft"}, "Approval is not forever. Checking again looks up GST status and the watchlist.")), h("button", {class: "main", onclick: async e => {
      e.target.disabled = true; const r = await api("vendors/recheck", {}); notice = `Checked ${r.checked} vendors. ` + (r.paused.length ? "Paused: " + r.paused.join(", ") : "Nothing new found."); toast(`Checked ${r.checked} vendors.`); drawn = ""; refresh(); }}, "Check all vendors again")),
    notice && h("p", {role: "status", class: "card"}, linked(notice)),
    h("div", {class: "card"}, table(["Vendor", "Status", "Risk", "On time", "Correct invoices", "Needs attention"], vs.map(v => h("tr", {}, h("td", {}, h("a", {href: "#" + v.id}, v.legal_name)), h("td", {}, vpill(v)), h("td", {}, v.level), h("td", {}, meter(v.score.on_time)), h("td", {}, meter(v.score.invoice_ok)), h("td", {}, v.alerts.length ? h("ul", {class: "alerts small"}, v.alerts.map(a => h("li", {}, a))) : "")))))));
}
function vendorPage(v) {
  if (!v) return main.replaceChildren(h("h1", {}, "Vendor not found"));
  const onTime = h("input", {type: "checkbox", checked: true}), ok = h("input", {type: "checkbox", checked: true}), reason = h("input", {autocomplete: "off"}), err = h("p", {class: "err", role: "alert"});
  const n = v.id.slice(2), action = v.status === "Paused" ? "resume" : "pause", num = (x, t) => h("button", {onclick: () => flash("log")}, h("b", {}, x), t);
  const flash = id => { const e = document.getElementById(id); if (!e) return; e.scrollIntoView({block: "center", behavior: "smooth"}); e.classList.remove("flash"); void e.offsetWidth; e.classList.add("flash"); };
  const goes = a => /insurance/i.test(a) ? "f-Insurance" : /contract/i.test(a) ? "f-Contract" : /gst/i.test(a) ? "f-GSTIN" : "log";
  const copy = t => h("button", {class: "quick", title: "Copy", onclick: async e => { const b = e.target; try { await navigator.clipboard.writeText(t); b.textContent = "Copied"; } catch { b.textContent = "Copy failed"; } setTimeout(() => { b.textContent = t; }, 1200); }}, t);
  const facts = [["GSTIN", copy(v.gstin)], ["PAN", copy(v.pan)], ["Bank account", "ending " + v.account_number.slice(-4)], ["Pay within", v.terms ? v.terms.payment_days + " days" : "Terms not accepted yet"], ["Contract ends", v.contract_end ? nice(v.contract_end) : "-"], ["Insurance ends", v.insurance_until ? nice(v.insurance_until) : "Not required"], ["Application", v.case_id ? h("a", {href: "#" + v.case_id}, "Open application " + v.case_id) : "Added before this system"]];
  main.replaceChildren(h("div", {class: "gap"}, h("div", {class: "row"}, h("div", {class: "grow"}, h("h1", {}, v.legal_name), h("div", {class: "row"}, vpill(v), h("span", {class: "soft"}, `${v.id}, ${v.level.toLowerCase()} risk`))), h("a", {class: "btn", href: "#vendors"}, "All vendors"), h("a", {class: "btn", href: `/api/vendors/${n}/finance.csv`}, "Download finance file")),
    v.alerts.length > 0 && h("div", {class: "card"}, h("h2", {}, "Needs attention"), h("div", {class: "links"}, v.alerts.map(a => h("button", {onclick: () => flash(goes(a))}, a)))),
    h("div", {class: "nums", style: "grid-template-columns:repeat(3,1fr)"}, num(String(v.score.deliveries), "deliveries"), num(pctOr(v.score.on_time), "on time"), num(pctOr(v.score.invoice_ok), "correct invoices")),
    h("div", {class: "work"}, h("div", {class: "gap"}, h("div", {class: "card"}, h("h2", {}, "Record"), h("table", {}, h("tbody", {}, facts.map(([a, b]) => h("tr", {id: "f-" + a.split(" ")[0]}, h("th", {}, a), h("td", {}, b)))))),
        h("div", {class: "card", id: "log"}, h("h2", {}, "Deliveries"), v.events.length ? table(["Date", "Arrived", "Invoice"], [...v.events].reverse().map(e => h("tr", {}, h("td", {"data-v": +new Date(e.at || 0)}, e.at ? when(e.at) : "Earlier"), h("td", {}, h("span", {class: "pill " + (e.on_time ? "pass" : "fix")}, e.on_time ? "On time" : "Late")), h("td", {}, h("span", {class: "pill " + (e.invoice_ok ? "pass" : "fix")}, e.invoice_ok ? "Correct" : "Wrong"))))) : h("p", {class: "soft"}, "None recorded yet."))),
      h("div", {class: "gap"}, v.status === "Active" && h("div", {class: "card"}, h("h2", {}, "Record a delivery"), h("label", {class: "row"}, h("span", {}, onTime), "It arrived on time"), h("label", {class: "row"}, h("span", {}, ok), "The invoice was correct"),
          h("button", {style: "margin-top:12px", onclick: async () => { await api(`vendors/${n}/deliveries`, {on_time: onTime.checked, invoice_ok: ok.checked}); document.activeElement.blur(); refresh(); }}, "Save delivery")),
        v.status !== "Setting up" && h("div", {class: "card"}, h("h2", {}, action === "pause" ? "Pause payments" : "Resume payments"), h("label", {}, "Reason", reason), err,
          h("button", {style: "margin-top:12px", onclick: async () => { try { await api(`vendors/${n}/status`, {action, checker: me, reason: reason.value}); refresh(); } catch { err.textContent = "Add a reason of at least 10 characters."; } }}, action === "pause" ? "Pause" : "Resume")),
        v.notes.length > 0 && h("div", {class: "card"}, h("h2", {}, "History"), h("ul", {class: "hist"}, v.notes.map(e => h("li", {}, h("strong", {}, e.who), h("span", {class: "src"}, when(e.at)), h("p", {class: "small"}, e.what)))))))));
}
function requestPage() {
  const box = {}, input = (k, label, props) => h("label", {class: k === "need" ? "wide" : null}, label, box[k] = h("input", {autocomplete: "off", ...props}));
  const access = h("input", {type: "checkbox"}), err = h("p", {class: "err", role: "alert", style: "margin-top:12px"});
  main.replaceChildren(h("div", {class: "gap"}, h("div", {}, h("h1", {}, "Request a vendor"), h("p", {class: "soft"}, "Say what you need and who needs it. We screen the name, then you get a link to send to the vendor.")),
    h("div", {class: "work"}, h("div", {class: "card"}, h("div", {class: "fields"}, input("vendor_name", "Vendor's company name"), input("spend", "Expected yearly spend (Rs)", {type: "number", min: "0"}), input("need", "What do you need from them?"), input("owner", "Requested by", {value: "Ravi Menon"}), input("department", "Department", {value: "Purchasing"})),
      h("label", {class: "row", style: "margin-top:16px;flex-wrap:nowrap"}, h("span", {}, access), "They will handle our customers' data"), err,
      h("button", {class: "main", style: "margin-top:16px", onclick: async () => {
        const v = k => box[k].value.trim();
        if (v("vendor_name").length < 2 || v("need").length < 10 || v("owner").length < 2 || v("department").length < 2 || !/^\d+$/.test(v("spend"))) { err.textContent = "Fill in every box. Describe the need in at least 10 characters, and give the spend as a whole number."; return; }
        err.textContent = "";
        try { await api("requests", {vendor_name: v("vendor_name"), need: v("need"), owner: v("owner"), department: v("department"), spend: +v("spend"), data_access: access.checked}); ["vendor_name", "need", "spend"].forEach(k => { box[k].value = ""; }); access.checked = false; refresh(); } catch (x) { err.textContent = x.message; }
      }}, "Screen and create link")), h("div", {id: "requests"}))));
}
function requestList() {
  const open = data.requests.filter(r => !r.case_id), used = data.requests.filter(r => r.case_id).slice(0, 8);
  document.getElementById("requests").replaceChildren(h("div", {class: "gap"}, open.map(r => {
    const link = location.origin + "/vendor?invite=" + r.token;
    return h("div", {class: "card"}, h("div", {class: "row"}, h("h2", {class: "grow"}, r.vendor_name), h("span", {class: "pill " + (r.blocked ? "reject" : r.risk === "High" ? "hold" : "pass")}, r.blocked ? "Stopped" : r.risk + " risk")),
      h("p", {class: "small soft"}, `${r.need}. Requested by ${r.owner}, ${r.department}. ${rupees(r.spend)} a year.`),
      h("p", {style: "margin-top:8px"}, r.screen.length ? r.screen.map(s => linked(s.text)) : "Screening passed: not on the watchlist, and not already a vendor."),
      !r.blocked && h("div", {class: "row", style: "margin-top:12px"}, copyButton("Copy vendor link", link), h("a", {class: "btn tiny", href: link}, "Open as the vendor")));
  }), h("div", {class: "card"}, h("h2", {}, "Requests that became applications"), used.length ? h("div", {class: "links"}, used.map(r => h("a", {href: "#" + r.case_id}, h("b", {}, r.vendor_name), h("span", {class: "small soft"}, `${r.owner}, ${rupees(r.spend)} a year`)))) : h("p", {class: "soft"}, "None yet."))));
}
addEventListener("hashchange", () => {
  const inQueue = location.hash.startsWith("#queue") && main.dataset.page === "queue";
  drawn = caseDrawn = notice = ""; tip(""); if (!inQueue) { group = ""; scrollTo(0, 0); } refresh();
});
refresh();
