"""Web app: vendor pages, finance pages, and the process that runs in the background and saves every step."""
import base64
import binascii
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import brief
import checks
import documents
import lifecycle
import message

HERE = Path(__file__).parent
DB = os.getenv("DB_PATH", str(HERE / "onboarding.db"))
PAUSE = float(os.getenv("STAGE_PAUSE", "0.7"))  # the rules take milliseconds; the pause lets people follow along
DEMO = json.loads((HERE / "data" / "demo.json").read_text())
HISTORY = os.getenv("SEED_HISTORY", "1") == "1"
BRIEFS = {}  # one per case and try
CLOCK = None  # set only while the month of demo records is being made
LOCK = threading.RLock()  # one change at a time, so two people cannot act on the same case at once


# ---------- storage: four small tables, each record kept as JSON ----------

def db():
    con = sqlite3.connect(DB, timeout=10)
    con.execute("PRAGMA synchronous=OFF")  # demo data can be rebuilt, so speed matters more than surviving a power cut
    con.row_factory = sqlite3.Row
    return con


def reset_data():
    with LOCK, db() as con:
        for table in ("vendors", "requests", "cases"):
            con.execute(f"DROP TABLE IF EXISTS {table}")
            con.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, token TEXT, data TEXT)")
        con.execute("DROP TABLE IF EXISTS files")
        con.execute("CREATE TABLE files (case_id INTEGER, kind TEXT, data BLOB, PRIMARY KEY (case_id, kind))")
        for v in DEMO["vendors"]:
            v = dict(v, contract_end=lifecycle.days_from_today(v["contract_days"]),
                     insurance_until=lifecycle.days_from_today(v["insurance_days"]))
            con.execute("INSERT INTO vendors VALUES (?, '', ?)", (int(v["id"][2:]), json.dumps(v)))


def everything(table):
    with db() as con:
        return [json.loads(r["data"]) for r in con.execute(f"SELECT data FROM {table} ORDER BY id")]


def find(table, column, value):
    with db() as con:
        row = con.execute(f"SELECT data FROM {table} WHERE {column} = ?", (value,)).fetchone()
    if not row:
        raise HTTPException(404, "Not found. The demo data may have been reset.")
    return json.loads(row["data"])


def add(table, record):
    with db() as con:
        record["id"] = con.execute(f"INSERT INTO {table} (token, data) VALUES (?, '{{}}')", (record.get("token", ""),)).lastrowid
        con.execute(f"UPDATE {table} SET data = ? WHERE id = ?", (json.dumps(record), record["id"]))
    return record


def save(table, record):
    record["updated"] = now()
    key = int(str(record["id"]).removeprefix("V-"))
    with db() as con:
        con.execute(f"UPDATE {table} SET data = ? WHERE id = ?", (json.dumps(record), key))


def now():
    return (CLOCK or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def log(case, who, what):
    case["history"].append({"at": now(), "who": who, "what": what})


# ---------- the run: checks, then the decision ----------

def facts(case):
    return {**case["form"], "answers": case["answers"], "docs": case["docs"], "request": case["request"]}


def known_vendors(case):
    """Everyone who submits the same demo example uses the same invented company. Those copies must not count as duplicates of each other."""
    return [v for v in everything("vendors") if not (case.get("sample") and v.get("sample") == case["sample"])]


def run(case_id, pause=PAUSE):
    case = find("cases", "id", case_id)
    try:
        found = []
        for i, (name, question, check) in enumerate(checks.STAGES):
            stage = case["stages"][i]
            if checks.skipped(i, case["stages"]):
                stage["state"] = "skipped"
                save("cases", case)
                continue
            stage["state"] = "running"
            save("cases", case)
            time.sleep(pause)
            stage["results"] = check(facts(case), known_vendors(case))
            stage["state"] = "done"
            found += stage["results"]
            save("cases", case)
        with LOCK:
            status, waiting_on = checks.decide(found)
            case["compare"] = checks.side_by_side(facts(case))
            wanted = "reject" if status == "rejected" else "fix"
            finish(case, status, waiting_on, [r for r in found if r["ask"] and r["result"] == wanted])
            save("cases", case)
    except Exception as error:  # fail safe: a broken run must never approve anyone
        print("run failed:", repr(error))
        for stage in case["stages"]:
            if stage["state"] in ("running", "waiting"):
                stage["state"] = "skipped"
        log(case, "Process", "The run hit a technical error, so a person must look at it")
        finish(case, "pending", "checker", [])
        save("cases", case)


def finish(case, status, waiting_on, asks):
    """`asks` are findings with an `ask` text and the `fields` the vendor may correct."""
    case.update(status=status, waiting_on=waiting_on, decided=now())
    case["asks"] = [{"text": a["ask"], "fields": a["fields"]} for a in asks] if waiting_on == "vendor" else []
    text, writer = message.write(case["form"]["legal_name"], status, waiting_on, [a["ask"] for a in asks], use_ai=CLOCK is None)
    case["message"] = {"text": text, "writer": writer}
    label = {"checker": "Pending, waiting for the finance team", "vendor": "Pending, waiting for the vendor"}
    log(case, "Process", f"Decision: {label.get(waiting_on, status.capitalize())}")
    if status == "approved":
        after_approval(case)


def after_approval(case):
    """Creates the vendor record (not payable yet). Low-risk vendors get the standard terms straight away."""
    level, _ = lifecycle.risk(case["request"])
    policy = case["docs"].get("insurance", {}).get("facts", {})
    with db() as con:
        number = con.execute("SELECT COALESCE(MAX(id), 1000) + 1 FROM vendors").fetchone()[0]
        vendor = {"id": f"V-{number}", **case["form"], "status": "Setting up", "level": level, "events": [], "notes": [],
                  "insurance_until": policy.get("until"), "contract_end": None, "terms": None, "case_id": case["id"], "sample": case.get("sample", "")}
        con.execute("INSERT INTO vendors VALUES (?, '', ?)", (number, json.dumps(vendor)))
    case.update(vendor_id=vendor["id"], terms=lifecycle.standard_terms(case["request"]), phase="terms" if level == "High" else "terms_sent")
    log(case, "Process", f"Created vendor {vendor['id']}. Payments stay off until the terms are accepted and the setup is done")
    log(case, "Process", "Drafted terms for the finance team to review" if level == "High" else "Sent the standard terms to the vendor")


def start(case, form, answers):
    case.update(form=form, answers=answers, status="running", waiting_on=None, message=None, asks=[], compare=[],
                attempt=case["attempt"] + 1,
                stages=[{"name": n, "question": q, "state": "waiting", "results": []} for n, q, _ in checks.STAGES])


def differences(case, form, files):
    """What the vendor changed since the last try, old value beside new, so nobody has to compare two forms by eye."""
    rows = [{"label": checks.FIELDS[k], "old": case["form"][k], "new": form[k]} for k in checks.FIELDS if form[k] != case["form"][k]]
    for k, name in files.items():
        old = case["docs"].get(k, {"filename": "", "type": k})
        wrong = f" (it was a {documents.DOCS[old['type']]})" if old["type"] not in ("", k) else ""
        rows.append({"label": documents.DOCS[k], "old": old["filename"] + wrong, "new": name})
    return rows


def add_history():
    """A month of demo records. Each one goes through the same checks as a live case; only the dates are set back."""
    global CLOCK
    if not HISTORY:
        return
    with LOCK:
        for h in DEMO["history"]:
            CLOCK = datetime.now(timezone.utc) - timedelta(days=h["days_ago"], minutes=h["minutes"])
            request = make_request(h["request"])
            case = make_case(request, h["form"], h["answers"])
            case.update(demo=True, docs=h["docs"])
            save("cases", case)
            run(case["id"], pause=0)
            for later, step in h["then"]:
                CLOCK += timedelta(hours=later)
                case = find("cases", "id", case["id"])
                if step["do"] == "resubmit":
                    case["changes"] = differences(case, step["form"], {k: d["filename"] for k, d in step["docs"].items() if d != case["docs"].get(k)})
                    start(case, step["form"], case["answers"])
                    case["docs"] = step["docs"]
                    log(case, "Vendor", "Resubmitted the corrected details")
                    save("cases", case)
                    run(case["id"], pause=0)
                elif step["do"] == "review":
                    review(case["id"], Review(**step["body"]))
                else:
                    if case["phase"] == "terms":
                        send_terms(case["id"], Terms(**case["terms"]))
                    answer_terms(case["token"], TermsReply(action="accept", name=step["name"]))
                    finish_training(case["token"])
        CLOCK = None


# ---------- what the pages may send ----------

class Request(BaseModel):
    vendor_name: str = Field(min_length=2, max_length=120)
    need: str = Field(min_length=10, max_length=300)
    department: str = Field(min_length=2, max_length=60)
    owner: str = Field(min_length=2, max_length=60)
    spend: int = Field(ge=0, le=10**12)
    data_access: bool


class Upload(BaseModel):
    filename: str = Field(max_length=120)
    data: str = Field(max_length=2_800_000)  # base64, about 2 MB


class Form(BaseModel):
    legal_name: str = Field("", max_length=120)
    address: str = Field("", max_length=250)
    state: str = Field("", max_length=60)
    pan: str = Field("", max_length=20)
    gstin: str = Field("", max_length=25)
    account_holder: str = Field("", max_length=120)
    account_number: str = Field("", max_length=30)
    ifsc: str = Field("", max_length=20)
    email: str = Field("", max_length=120)
    answers: dict[Literal["conflict", "sec_encrypt", "sec_access", "sec_breach"], Literal["Yes", "No", ""]] = {}
    docs: dict[Literal["gst", "pan", "bank", "insurance"], Upload] = {}
    invite: str = Field("", max_length=60)
    sample: str = Field("", max_length=30)  # which demo example this is, if any


class Review(BaseModel):
    action: Literal["approve", "reject", "ask"]
    checker: str = Field(min_length=2, max_length=60)
    reason: str = Field(min_length=10, max_length=500)
    ask: str = Field("", max_length=500)


class Terms(BaseModel):
    price: str = Field(min_length=2, max_length=200)
    payment_days: int = Field(ge=0, le=120)
    delivery: str = Field(min_length=2, max_length=200)
    service: str = Field(min_length=2, max_length=200)
    months: int = Field(ge=1, le=60)


class TermsReply(BaseModel):
    action: Literal["accept", "change"]
    name: str = Field(min_length=2, max_length=60)
    note: str = Field("", max_length=500)


class Delivery(BaseModel):
    on_time: bool
    invoice_ok: bool


class PauseChange(BaseModel):
    action: Literal["pause", "resume"]
    checker: str = Field(min_length=2, max_length=60)
    reason: str = Field(min_length=10, max_length=300)


@asynccontextmanager
async def lifespan(_):
    reset_data()
    add_history()
    yield


app = FastAPI(title="Vendor onboarding", lifespan=lifespan)


@app.middleware("http")
async def always_fresh(request, call_next):
    """Browsers ask before reusing a saved page or style, so an update shows up on a normal refresh."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.mount("/samples", StaticFiles(directory=HERE / "data" / "samples"), name="samples")


# ---------- pages ----------

@app.get("/")
def home_page():
    return FileResponse(HERE / "static" / "home.html")


@app.get("/vendor")
def vendor_page():
    return FileResponse(HERE / "static" / "vendor.html")


@app.get("/finance")
def checker_page():
    return FileResponse(HERE / "static" / "finance.html")


@app.get("/api/setup")
def setup():
    samples = [{**s, "needs": lifecycle.needs(s["request"])} for s in DEMO["samples"]]
    return {"samples": samples, "states": sorted(checks.STATES.values()), "fields": checks.FIELDS, "docs": documents.DOCS,
            "state_codes": checks.STATES, "questions": lifecycle.QUESTIONS, "rules": lifecycle.RULES, "needs": lifecycle.needs(None)}


# ---------- the live check on the sign-in page: a sample goes through the real rules, and nothing is saved ----------

def sample_file(key, kind):
    if key not in {s["key"] for s in DEMO["samples"]} or kind not in documents.DOCS:
        raise HTTPException(404, "No such demo case.")
    for ending in ("pdf", "jpg"):
        path = HERE / "data" / "samples" / key / f"{kind}.{ending}"
        if path.exists():
            return path
    raise HTTPException(404, "No such document.")


@app.get("/api/samples/{key}")
def try_sample(key: str):
    sample = next((s for s in DEMO["samples"] if s["key"] == key), None)
    if not sample:
        raise HTTPException(404, "No such demo case.")
    docs, pictures = {}, {}
    for kind in lifecycle.needs(sample["request"])["docs"]:
        path = sample_file(key, kind)
        pictures[kind] = path.read_bytes()
        docs[kind] = {"filename": path.name, **documents.read(pictures[kind])}
    form = checks.clean(sample["form"])
    f, found, stages = {**form, "answers": sample["answers"], "docs": docs, "request": sample["request"]}, [], []
    for i, (name, _, check) in enumerate(checks.STAGES):
        skip = checks.skipped(i, stages)
        results = [] if skip else check(f, DEMO["vendors"])
        found += results
        stages.append({"name": name, "state": "skipped" if skip else "done", "results": results})
    status, waiting_on = checks.decide(found)
    return {"key": key, "title": sample["title"], "about": sample["about"], "name": form["legal_name"], "stages": stages, "status": status,
            "waiting_on": waiting_on, "docs": {k: document_view(form, d, pictures[k]) for k, d in docs.items()}}


@app.get("/api/samples/{key}/{kind}.png")
def sample_picture(key: str, kind: str):
    return picture(sample_file(key, kind).read_bytes())


def picture(data):
    try:
        return Response(documents.page_png(data), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
    except Exception:
        raise HTTPException(422, "This file could not be shown.")


def document_view(form, doc, data, judge=True):
    """What was read from a document and where it is on the page. `judge` adds whether each value matches the form."""
    same = checks.matches(form, doc)
    why = doc.get("why", "")
    return {"type": doc["type"], "reader": doc["reader"], "file": bool(data), "why": why,
            "looks": documents.OTHER.get(why, ""), "problem": documents.PROBLEM.get(why, ""),
            "missing": [k for k, v in doc["facts"].items() if not v],
            "facts": [{"key": k, "value": v, "same": same[k] if judge else None, "box": documents.place(data, v) if data else None}
                      for k, v in doc["facts"].items() if v]}


# ---------- vendor side ----------

def decode_files(uploads):
    """Rejects anything that is not a PDF or picture, then reads each file. Runs before the lock, because AI reading can be slow."""
    ready = {}
    for kind, up in uploads.items():
        try:
            data = base64.b64decode(up.data, validate=True)
        except binascii.Error:
            raise HTTPException(400, "The file did not arrive properly. Please try again.")
        if not documents.accepted(data):
            raise HTTPException(400, f"{documents.DOCS[kind]}: please upload a PDF, JPG or PNG.")
        ready[kind] = (up.filename, data, documents.read(data))
    return ready


def keep_files(case, ready):
    """Keeps each file and what was read from it, so finance can open it. Files not sent again stay as they were."""
    for kind, (filename, data, read) in ready.items():
        case["docs"][kind] = {"filename": filename, **read}
        with db() as con:
            con.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (case["id"], kind, data))
    return [documents.DOCS[kind] for kind in ready]


@app.post("/api/quick-check")
def quick_check(form: Form):
    return checks.quick(checks.clean(form.model_dump()))


def open_upload(up):
    try:
        data = base64.b64decode(up.data, validate=True)
    except binascii.Error:
        raise HTTPException(400, "The file did not arrive properly. Please try again.")
    if not documents.accepted(data):
        raise HTTPException(400, "Please upload a PDF, JPG or PNG.")
    return data


@app.post("/api/preview")
def preview(up: Upload):
    """Shows vendors the file they picked. Nothing is saved."""
    return picture(open_upload(up))


@app.post("/api/read")
def read_upload(up: Upload):
    """Reads a file the vendor picked, so the form can fill itself. Nothing is saved, and it says nothing about risk."""
    data = open_upload(up)
    return document_view(checks.clean({}), documents.read(data), data, judge=False)


@app.get("/api/vendor/{token}/files/{kind}.png")
def vendor_picture(token: str, kind: str):
    return picture(get_file(find("cases", "token", token)["id"], kind).body)


@app.get("/api/invite/{token}")
def invite(token: str):
    request = find("requests", "token", token)
    return {"vendor_name": request["vendor_name"], "need": request["need"], "used": bool(request["case_id"]), "needs": lifecycle.needs(request)}


def make_case(request, form, answers):
    case = {"token": secrets.token_urlsafe(16), "attempt": 0, "created": now(), "updated": now(), "history": [], "vendor_id": None, "docs": {},
            "request": request, "phase": None, "terms": None, "terms_note": "", "changes": [], "risk": lifecycle.risk(request)[0]}
    start(case, form, answers)
    if request:
        log(case, f"{request['owner']} ({request['department']})", f"Requested this vendor: {request['need']}")
    log(case, "Vendor", "Submitted the application")
    add("cases", case)
    if request:
        request["case_id"] = case["id"]
        save("requests", request)
    return case


@app.post("/api/vendor", status_code=201)
def submit(form: Form, tasks: BackgroundTasks):
    ready = decode_files(form.docs)
    with LOCK:
        request = find("requests", "token", form.invite) if form.invite else None
        if request and (request["case_id"] or request["blocked"]):
            raise HTTPException(409, "This invitation is no longer open.")
        case = make_case(request, checks.clean(form.model_dump()), dict(form.answers))
        case["sample"] = form.sample if form.sample in {s["key"] for s in DEMO["samples"]} else ""
        keep_files(case, ready)
        save("cases", case)
    tasks.add_task(run, case["id"])
    return {"token": case["token"]}


@app.get("/api/vendor/{token}")
def vendor_view(token: str):
    """What the vendor may see: never the internal reasons, not even that something looked risky."""
    case = find("cases", "token", token)
    status = "review" if case["waiting_on"] == "checker" else "fix" if case["waiting_on"] == "vendor" else case["status"]
    return {"status": status, "phase": case["phase"], "form": case["form"], "answers": case["answers"], "asks": case["asks"],
            "number": case["id"], "vendor_id": case["vendor_id"], "terms": case["terms"] if case["phase"] not in (None, "terms") else None,
            "message": case["message"] and case["message"]["text"], "docs": {k: d["filename"] for k, d in case["docs"].items()},
            "views": views(case, judge=False), "attempt": case["attempt"],
            "needs": lifecycle.needs(case["request"])}


@app.post("/api/vendor/{token}/resubmit")
def resubmit(token: str, form: Form, tasks: BackgroundTasks):
    ready = decode_files(form.docs)
    with LOCK:
        case = find("cases", "token", token)
        if case["waiting_on"] != "vendor":
            raise HTTPException(409, "This application is not waiting for changes.")
        new, answers = checks.clean(form.model_dump()), {**case["answers"], **form.answers}
        changes = differences(case, new, {k: v[0] for k, v in ready.items()})
        changed = [checks.FIELDS[k] for k in checks.FIELDS if new[k] != case["form"][k]]
        changed += ["Answers"] if answers != case["answers"] else []
        changed += keep_files(case, ready)
        if not changed:
            raise HTTPException(400, "Nothing was changed yet.")
        start(case, new, answers)
        case["changes"] = changes
        log(case, "Vendor", "Resubmitted. Changed: " + ", ".join(changed))
        save("cases", case)
    tasks.add_task(run, case["id"])
    return {"token": token}


@app.post("/api/vendor/{token}/terms")
def answer_terms(token: str, body: TermsReply):
    with LOCK:
        case = find("cases", "token", token)
        if case["phase"] != "terms_sent":
            raise HTTPException(409, "There are no terms waiting for your answer.")
        name = body.name.strip()
        if body.action == "change":
            if len(body.note.strip()) < 5:
                raise HTTPException(400, "Tell us what you would like to change.")
            case.update(phase="terms", terms_note=body.note.strip())
            log(case, f"{name} (vendor)", f"Asked to change the terms: {body.note.strip()}")
        else:
            case["phase"] = "training"
            log(case, f"{name} (vendor)", "Accepted the terms")
            vendor = find("vendors", "id", int(case["vendor_id"][2:]))
            vendor.update(terms=case["terms"], contract_end=lifecycle.days_from_today(round(case["terms"]["months"] * 30.4)))
            save("vendors", vendor)
            log(case, "Process", "Set the payment terms and prepared the finance system file")
        save("cases", case)
    return {"ok": True}


@app.post("/api/vendor/{token}/ready")
def finish_training(token: str):
    with LOCK:
        case = find("cases", "token", token)
        if case["phase"] != "training":
            raise HTTPException(409, "This step is not open.")
        case["phase"] = "active"
        vendor = find("vendors", "id", int(case["vendor_id"][2:]))
        if vendor["status"] == "Setting up":
            vendor["status"] = "Active"
            save("vendors", vendor)
        log(case, "Vendor", "Confirmed the invoicing rules")
        log(case, "Process", f"{case['vendor_id']} is active and can be paid")
        save("cases", case)
    return {"ok": True}


# ---------- finance side (called "checker" in the code: maker and checker) ----------

@app.get("/api/work")
def work():
    with LOCK:  # never a half-filled list while the demo data is being reset
        vendors = [{**v, **lifecycle.tracking(v)} for v in everything("vendors")]
        return {"cases": [summary(c) for c in everything("cases")[::-1][:300]], "vendors": vendors,
                "requests": everything("requests")[::-1][:100], "ai": bool(documents.ai_settings())}


def summary(case):
    """One line for lists and charts. The full case is loaded only when it is opened."""
    order = ["fix", "hold", "reject"]
    found = [r for s in case["stages"] for r in s["results"] if r["result"] in order]
    found.sort(key=lambda r: -order.index(r["result"]))
    request = case["request"] or {}
    return {"id": case["id"], "name": case["form"]["legal_name"] or "No name given", "status": case["status"], "waiting_on": case["waiting_on"],
            "phase": case["phase"], "attempt": case["attempt"], "created": case["created"], "updated": case["updated"],
            "decided": case.get("decided"), "reasons": [r["name"] for r in found], "detail": found[0]["detail"] if found else "",
            "risk": case["risk"], "spend": request.get("spend", 0), "owner": request.get("owner", ""), "demo": case.get("demo", False),
            "person": any(e["who"].endswith("(finance)") for e in case["history"])}


@app.get("/api/cases/{case_id}")
def get_case(case_id: int):
    case = find("cases", "id", case_id)
    return {**case, "views": views(case), "brief": brief.template(brief.findings(case)) if case["waiting_on"] == "checker" else None}


def views(case, judge=True):
    with db() as con:
        files = {r["kind"]: r["data"] for r in con.execute("SELECT kind, data FROM files WHERE case_id = ?", (case["id"],))}
    return {k: document_view(case["form"], d, files.get(k), judge) for k, d in case["docs"].items()}


@app.post("/api/requests", status_code=201)
def new_request(body: Request):
    """Step 1: someone inside the company asks for a vendor. A quick screen runs before anyone contacts them."""
    return make_request(body.model_dump())


def make_request(body):
    screen = []
    for name in checks.REGISTER["watchlist"]:
        if checks.compare_names(name, body["vendor_name"]) != "different":
            screen.append({"stop": True, "text": f"Close to \"{name}\" on the list of banned companies."})
    for v in everything("vendors"):
        if checks.compare_names(v["legal_name"], body["vendor_name"]) != "different":
            screen.append({"stop": False, "text": f"You may already have this vendor: {v['id']} \"{v['legal_name']}\"."})
    request = {**body, "token": secrets.token_urlsafe(16), "created": now(), "case_id": None, "screen": screen,
               "blocked": any(s["stop"] for s in screen)}
    request["risk"], request["risk_why"] = lifecycle.risk(request)
    return add("requests", request)


@app.get("/api/cases/{case_id}/files/{kind}")
def get_file(case_id: int, kind: str):
    with db() as con:
        row = con.execute("SELECT data FROM files WHERE case_id = ? AND kind = ?", (case_id, kind)).fetchone()
    if not row:
        raise HTTPException(404, "File not found.")
    kinds = {b"%PDF": "application/pdf", b"\x89PNG": "image/png"}
    return Response(row["data"], media_type=kinds.get(row["data"][:4], "image/jpeg"), headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/cases/{case_id}/files/{kind}/page.png")
def get_page(case_id: int, kind: str):
    return picture(get_file(case_id, kind).body)


@app.post("/api/cases/{case_id}/brief")
def case_brief(case_id: int):
    """A short explanation of a held case and a question for the vendor. It explains the findings and never decides."""
    case = find("cases", "id", case_id)
    if case["waiting_on"] != "checker":
        raise HTTPException(409, "This case is not waiting for a decision.")
    key = (case["token"], case["attempt"])
    if key in BRIEFS:
        return BRIEFS[key]
    said = brief.write(case, [v["legal_name"] for v in everything("vendors")])
    if said["writer"] == "AI":  # a slow moment is not remembered, so the next look tries again
        if len(BRIEFS) >= 500:
            BRIEFS.clear()
        BRIEFS[key] = said
    return said


@app.post("/api/cases/{case_id}/review")
def review(case_id: int, body: Review):
    with LOCK:
        case = find("cases", "id", case_id)
        if case["waiting_on"] != "checker":
            raise HTTPException(409, "This case is not waiting for a decision.")
        who = body.checker.strip()
        if case["request"] and case["request"]["owner"].strip().lower() == who.lower():
            raise HTTPException(400, "The person who requested a vendor cannot also approve it. Someone else must decide.")
        ask = body.ask.strip()
        if body.action == "ask" and not ask:
            raise HTTPException(400, "Write what the vendor should send.")
        words = {"approve": "Approved", "reject": "Rejected", "ask": "Asked the vendor for more"}
        log(case, f"{who} (finance)", f"{words[body.action]}. Reason: {body.reason.strip()}")
        status, waiting_on = {"approve": ("approved", None), "reject": ("rejected", None), "ask": ("pending", "vendor")}[body.action]
        finish(case, status, waiting_on, [{"ask": ask, "fields": []}] if body.action == "ask" else [])
        save("cases", case)
    return case


@app.post("/api/cases/{case_id}/terms")
def send_terms(case_id: int, body: Terms):
    with LOCK:
        case = find("cases", "id", case_id)
        if case["phase"] != "terms":
            raise HTTPException(409, "The terms are not waiting for you.")
        case.update(terms=body.model_dump(), phase="terms_sent", terms_note="")
        log(case, "Finance team", "Sent the terms to the vendor")
        save("cases", case)
    return case


@app.post("/api/vendors/recheck")
def recheck():
    """Step 6: approval is not forever. Look every vendor up again and pause the ones that no longer pass."""
    paused = []
    with LOCK:
        for v in everything("vendors"):
            gst = checks.REGISTER["gst"].get(v["gstin"], {}).get("status", "Active")
            banned = any(checks.compare_names(w, v["legal_name"]) != "different" for w in checks.REGISTER["watchlist"])
            if v["status"] == "Active" and (gst != "Active" or banned):
                v.update(status="Paused", pause_reason="now on the watchlist" if banned else f"GST registration is {gst.lower()}")
                v["notes"].append({"at": now(), "who": "Process", "what": "Paused: " + v["pause_reason"]})
                save("vendors", v)
                paused.append(v["id"])
    return {"checked": len(everything("vendors")), "paused": paused}


@app.post("/api/vendors/{number}/deliveries")
def add_delivery(number: int, body: Delivery):
    with LOCK:
        vendor = find("vendors", "id", number)
        if vendor["status"] != "Active":
            raise HTTPException(409, "Only an active vendor can have deliveries.")
        vendor["events"].append({"at": now(), **body.model_dump()})
        save("vendors", vendor)
    return {"ok": True}


@app.post("/api/vendors/{number}/status")
def change_status(number: int, body: PauseChange):
    with LOCK:
        vendor = find("vendors", "id", number)
        if vendor["status"] != {"pause": "Active", "resume": "Paused"}[body.action]:
            raise HTTPException(409, "The vendor's status has already changed.")
        vendor.update(status="Paused" if body.action == "pause" else "Active", pause_reason=body.reason.strip())
        vendor["notes"].append({"at": now(), "who": f"{body.checker.strip()} (finance)", "what": f"{body.action.capitalize()}d: {body.reason.strip()}"})
        save("vendors", vendor)
    return {"ok": True}


@app.get("/api/vendors/{number}/finance.csv")
def finance_csv(number: int):
    vendor = find("vendors", "id", number)
    return Response(lifecycle.finance_file(vendor), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{vendor["id"]}.csv"'})


@app.post("/api/reset")
def reset():
    with LOCK:
        reset_data()
        add_history()
    return {"ok": True}
