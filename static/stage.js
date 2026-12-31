// The documents on screen, with a clickable box around every value that was read. Used on all three sides of the app.
const DOC = {gst: "GST certificate", pan: "PAN card", bank: "Cancelled cheque", insurance: "Insurance certificate"};
const FACT = {name: "Company name", gstin: "GSTIN", address: "Address", pan: "PAN", account_number: "Account number", ifsc: "IFSC", until: "Valid until"};
const factName = (kind, key) => kind === "bank" && key === "name" ? "Account holder" : FACT[key];

// Which value on which document is a finding about? Returns [document, value], or null if it is not about a document.
function spot(r) {
  const n = r.name.toLowerCase(), d = r.detail.toLowerCase();
  if (/^address/.test(n)) return ["gst", "address"];
  if (/insurance/.test(n)) return ["insurance", /ends?|ended|valid/.test(n) ? "until" : "name"];
  if (/ifsc|bank branch/.test(n)) return ["bank", "ifsc"];
  if (/bank account (used|not shared)|new bank account|account number/.test(n)) return ["bank", "account_number"];
  if (/account|cheque/.test(n)) return ["bank", /number|differ/.test(n) && /account number/.test(d) ? "account_number" : "name"];
  if (/pan card|pan format|pan type|pan inside|same pan/.test(n)) return ["pan", /name differs/.test(n) ? "name" : "pan"];
  if (/watchlist|already a vendor/.test(n)) return ["gst", "name"];
  if (/gst|state/.test(n)) return ["gst", /register name|certificate name/.test(n) ? "name" : "gstin"];
  if (/wrong document/.test(n)) return [Object.keys(DOC).find(k => d.includes("uploaded as the " + DOC[k].toLowerCase())) || "gst", ""];
  return null;
}
// docs: {kind: {src, facts: [{key, value, same, box}], off}}. onpick(kind, key) runs when a box is clicked.
function docStage(docs, {front, onpick, note} = {}) {
  const kinds = Object.keys(docs), el = h("div", {class: "stage"}), sheet = h("div", {class: "sheet"}), extra = h("div", {class: "small soft"}), thumbs = h("div", {class: "thumbs"});
  let now = kinds.includes(front) ? front : kinds[0], lit = "";
  const mood = f => f.same === false ? "bad" : f.same ? "good" : "plain";
  const box = (f, style) => h("button", {type: "button", class: `bx ${mood(f)}${f.key === lit ? " lit" : ""}`, style, title: `${factName(now, f.key)}: ${f.value}${f.same === false ? " (does not match)" : ""}`, "aria-label": `${factName(now, f.key)}: ${f.value}`,
    onclick: () => { lit = f.key; draw(); onpick && onpick(now, f.key); }}, style ? null : f.value);
  function draw() {
    const d = docs[now]; if (!d) return;
    sheet.replaceChildren(...(d.src ? [h("img", {src: d.src, alt: DOC[now]}), ...d.facts.filter(f => f.box).map(f => box(f, `left:${f.box[0]}%;top:${f.box[1]}%;width:${f.box[2]}%;height:${f.box[3]}%;--at:${(f.box[1] / 100 * .8).toFixed(2)}s`))]
      : [h("div", {class: "typed"}, h("b", {}, DOC[now]), d.facts.length ? d.facts.map(f => h("div", {}, factName(now, f.key), box(f))) : h("p", {}, "Nothing could be read from this file."))]), h("i", {class: "beam"}));
    const loose = d.src ? d.facts.filter(f => !f.box) : [];
    const text = note ? note(now, d) : ""; extra.hidden = !text && !loose.length;
    extra.replaceChildren(...(loose.length ? [h("p", {}, "Read from the picture: " + loose.map(f => `${factName(now, f.key)} ${f.value}`).join(", ") + ".")] : []), ...(text ? [h("p", {}, text)] : []));
    thumbs.hidden = kinds.length < 2;
    thumbs.replaceChildren(...kinds.map(k => h("button", {type: "button", class: "thumb" + (docs[k].off ? " off" : ""), "aria-pressed": String(k === now), onclick: () => show(k)}, docs[k].src ? h("img", {src: docs[k].src, alt: ""}) : h("i", {class: "blank"}, icon("file")), h("span", {}, DOC[k]))));
  }
  function show(kind, key = "") { if (kinds.includes(kind)) { now = kind; lit = key; draw(); } }
  function scan() { el.classList.remove("scan"); void el.offsetWidth; el.classList.add("scan"); setTimeout(() => el.classList.remove("scan"), 1300); }
  el.append(sheet, extra, thumbs); draw();
  return {el, show, scan, get now() { return now; }};
}
// What the vendor typed, what the document says and what the register or bank says, for the document on show. Null if there is nothing to compare.
const ROWS = {gst: {"Company name": "name", Address: "address", GSTIN: "gstin"}, pan: {"Company name": "name", PAN: "pan"}, bank: {"Account holder": "name", "Account number": "account_number", IFSC: "ifsc"}, insurance: {}};
function valueRows(compare, view, stage) {
  const k = stage.now, lines = view.type === k ? compare.filter(r => ROWS[k][r.label]) : [];
  if (!lines.length) return null;
  const cell = x => h("td", {class: x.same === false ? "bad" : x.same ? "good" : null}, x.value || "-");
  return h("table", {}, h("thead", {}, h("tr", {}, ["", "Application", "Document", k === "bank" ? "Bank" : k === "pan" ? "From GSTIN" : "GST register"].map(x => h("th", {}, x)))),
    h("tbody", {}, lines.map(r => h("tr", {class: "go", title: "Show it on the document", onclick: () => stage.show(k, ROWS[k][r.label])}, h("th", {}, r.label), h("td", {}, r.typed || "-", r.label === "Account holder" && r.register.same === false && h("div", {class: "small soft"}, "Applied as " + compare.find(x => x.label === "Company name").typed.replace(/ (Private|Pvt\.?) (Limited|Ltd\.?)$/i, ""))), cell(r.document), k === "pan" && r.label === "Company name" ? h("td", {}, "-") : cell(r.register)))));
}
