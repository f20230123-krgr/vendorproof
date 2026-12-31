import base64
import os
import sys
import tempfile
from pathlib import Path

os.environ.update(STAGE_PAUSE="0", SEED_HISTORY="0", DB_PATH=os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).parents[1]))

import httpx
import pytest
from fastapi.testclient import TestClient

import app as web
import checks
import documents
import message

SAMPLES = {s["key"]: s for s in web.DEMO["samples"]}


@pytest.fixture(autouse=True)
def fresh_ai(monkeypatch):
    """No key, nothing remembered: each test starts the same way on every computer."""
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "AI_DAILY_LIMIT"):
        monkeypatch.delenv(k, raising=False)
    documents.AI_READS.clear()
    documents.AI_USE.update(day="", calls=0)
    web.BRIEFS.clear()


@pytest.fixture
def client():
    with TestClient(web.app) as c:
        yield c


def files(folder):
    base = Path(web.HERE) / "data" / "samples" / folder
    return {p.stem: {"filename": p.name, "data": base64.b64encode(p.read_bytes()).decode()} for p in base.glob("*.*")}


def send(client, form, docs=None, request=None, answers=None):
    """`docs` is a sample folder. By default, everything comes from the sample with this company name."""
    sample = next((s for s in SAMPLES.values() if s["form"]["legal_name"] == form.get("legal_name")), SAMPLES["happy"])
    invite = client.post("/api/requests", json=request or sample["request"]).json()["token"]
    r = client.post("/api/vendor", json={**form, "invite": invite, "answers": answers or sample["answers"],
                                         "docs": files(docs or sample["key"]) if form else {}})
    assert r.status_code == 201, r.text
    return latest(client)


def latest(client):
    return client.get(f"/api/cases/{client.get('/api/work').json()['cases'][0]['id']}").json()


def fresh(client, case):
    return client.get(f"/api/cases/{case['id']}").json()


def named(case, name):
    return [r for s in case["stages"] for r in s["results"] if r["name"] == name]


@pytest.mark.parametrize("key,status,waiting_on", [
    ("happy", "approved", None), ("shared_bank", "pending", "checker"), ("same_gstin", "pending", "checker"),
    ("close_name", "pending", "checker"), ("resubmit", "pending", "vendor"), ("bank_name", "pending", "vendor"),
    ("cancelled", "rejected", None), ("high_risk", "pending", "checker")])
def test_samples(client, key, status, waiting_on):
    case = send(client, SAMPLES[key]["form"])
    assert (case["status"], case["waiting_on"]) == (status, waiting_on)


@pytest.mark.parametrize("key", ["resubmit", "bank_name"])
def test_resubmit_continues_same_case(client, key):
    case = send(client, SAMPLES[key]["form"])
    client.post(f"/api/vendor/{case['token']}/resubmit", json={**SAMPLES[key]["corrected"], "docs": files(key + "_corrected")})
    again = fresh(client, case)
    assert again["status"] == "approved" and again["attempt"] == 2
    assert len(client.get("/api/work").json()["cases"]) == 1


def test_all_problems_are_asked_at_once(client):
    case = send(client, SAMPLES["resubmit"]["form"])
    text = case["message"]["text"]
    assert "address" in text.lower() and "GSTIN" in text and "looks like a PAN card" in text
    assert [s["state"] for s in case["stages"]] == ["done", "done", "skipped", "skipped"]


@pytest.mark.parametrize("key", ["shared_bank", "same_gstin", "close_name"])
def test_message_does_not_reveal_the_reason(client, key):
    text = send(client, SAMPLES[key]["form"])["message"]["text"].lower()
    assert not any(w in text for w in ("fraud", "another vendor", "bank", "gstin", "deccan packaging", "lotus facility"))


def test_edge_case_reasons(client):
    assert named(send(client, SAMPLES["shared_bank"]["form"]), "Bank account used by another vendor")
    assert named(send(client, SAMPLES["same_gstin"]["form"]), "GSTIN used by another vendor")


def test_checker_must_give_a_reason_and_can_act_once(client):
    url = f"/api/cases/{send(client, SAMPLES['shared_bank']['form'])['id']}/review"
    assert client.post(url, json={"action": "approve", "checker": "Asha", "reason": "ok"}).status_code == 422
    good = {"action": "approve", "checker": "Asha", "reason": "Sister company, confirmed by phone"}
    assert client.post(url, json=good).json()["vendor_id"] == "V-1004"
    assert client.post(url, json=good).status_code == 409


def test_checker_can_ask_the_vendor(client):
    case = send(client, SAMPLES["close_name"]["form"])
    done = client.post(f"/api/cases/{case['id']}/review", json={
        "action": "ask", "checker": "Asha", "reason": "Names differ, need proof", "ask": "Please send a bank account in the name Sharma Traders."}).json()
    assert done["waiting_on"] == "vendor" and "in the name Sharma Traders" in done["message"]["text"]


def test_second_application_is_a_duplicate(client):
    send(client, SAMPLES["happy"]["form"])
    assert send(client, SAMPLES["happy"]["form"])["status"] == "rejected"


def test_known_vendor_with_new_bank_account_is_held(client):
    send(client, SAMPLES["happy"]["form"])
    case = send(client, {**SAMPLES["happy"]["form"], "account_number": "000012340015"}, "bank_name_corrected")
    assert case["waiting_on"] == "checker" and named(case, "New bank account for a known vendor")


def test_unknown_company_is_never_auto_approved(client):
    pan = "NEWCO0000Z"
    first = f"29{pan}1Z"
    case = send(client, {**SAMPLES["happy"]["form"], "legal_name": "New Co", "state": "Karnataka", "pan": pan,
                         "gstin": first + checks.gstin_check_character(first), "account_number": "123456789"}, "happy")
    assert case["waiting_on"] == "checker"


def test_misstated_account_holder_is_held(client):
    case = send(client, {**SAMPLES["bank_name"]["form"], "account_holder": "Verma Logistics Private Limited"})
    assert case["waiting_on"] == "checker" and named(case, "Account holder was misstated")


def test_empty_form(client):
    client.post("/api/vendor", json={})
    case = latest(client)
    assert case["waiting_on"] == "vendor" and len(case["stages"][0]["results"]) == 13


def test_error_goes_to_a_person(client, monkeypatch):
    def broken(form, vendors):
        raise RuntimeError("boom")
    monkeypatch.setattr(checks, "STAGES", [("Complete", "?", broken)])
    assert send(client, SAMPLES["happy"]["form"])["waiting_on"] == "checker"


def test_known_gstin_check_character():
    assert checks.gstin_check_character("27AAPFU0939F1Z") == "V"


def test_ai_failure_falls_back_to_template(monkeypatch):
    for k, v in {"LLM_API_KEY": "x", "LLM_BASE_URL": "http://127.0.0.1:9", "LLM_MODEL": "m"}.items():
        monkeypatch.setenv(k, v)
    text, writer = message.write("A", "pending", "vendor", ["Please provide your IFSC."])
    assert writer == "template" and "IFSC" in text


@pytest.mark.parametrize("key", ["shared_bank", "same_gstin", "close_name"])
def test_vendor_page_does_not_reveal_the_reason(client, key):
    token = send(client, SAMPLES[key]["form"])["token"]
    view = client.get(f"/api/vendor/{token}").json()
    assert view["status"] == "review" and not {"stages", "history", "compare", "request", "risk"} & set(view)
    assert view["asks"] == []


def test_document_that_differs_from_the_form(client):
    case = send(client, SAMPLES["happy"]["form"], "close_name")
    assert named(case, "PAN card number differs") and named(case, "PAN card name differs")


def test_scan_goes_to_a_person(client):
    docs = {**files("happy"), "pan": files("scan")["pan"]}
    invite = client.post("/api/requests", json=SAMPLES["happy"]["request"]).json()["token"]
    client.post("/api/vendor", json={**SAMPLES["happy"]["form"], "docs": docs, "invite": invite, "answers": {"conflict": "No"}})
    case = latest(client)
    assert case["waiting_on"] == "checker" and named(case, "PAN card could not be read")


def test_only_pdfs_are_accepted(client):
    docs = {"pan": {"filename": "x.pdf", "data": base64.b64encode(b"<script>").decode()}}
    assert client.post("/api/vendor", json={"docs": docs}).status_code == 400
    assert client.get("/api/work").json()["cases"] == []


def test_watchlist():
    form = {**checks.clean({"legal_name": "Blackridge Trading Pvt Ltd"}), "docs": {}, "answers": {}, "request": SAMPLES["happy"]["request"]}
    assert "hold" in [r["result"] for r in checks.risky(form, [])]


def test_side_by_side_marks_the_mismatch(client):
    rows = {r["label"]: r for r in send(client, SAMPLES["same_gstin"]["form"])["compare"]}
    assert rows["Company name"]["document"]["same"] is True and rows["Company name"]["register"]["same"] is False


# ---------- steps 1 and 3 to 6 ----------

def test_request_screening(client):
    ask = lambda name: client.post("/api/requests", json={**SAMPLES["happy"]["request"], "vendor_name": name}).json()
    assert ask("Blackridge Trading Pvt Ltd")["blocked"]
    again = ask("Deccan Packaging Pvt Ltd")
    assert again["screen"] and not again["blocked"]
    blocked = client.post("/api/vendor", json={"invite": ask("Blackridge Trading")["token"]})
    assert blocked.status_code == 409


def test_invite_works_once(client):
    case = send(client, SAMPLES["happy"]["form"])
    assert client.post("/api/vendor", json={"invite": case["request"]["token"]}).status_code == 409


def test_application_without_a_request_is_never_auto_approved(client):
    client.post("/api/vendor", json={**SAMPLES["happy"]["form"], "answers": {"conflict": "No"}, "docs": files("happy")})
    case = latest(client)
    assert case["waiting_on"] == "checker" and named(case, "High risk level")


def test_conflict_and_security_gap_are_held(client):
    s = SAMPLES["high_risk"]
    case = send(client, s["form"], answers={**s["answers"], "conflict": "Yes", "sec_encrypt": "No"})
    assert named(case, "Possible conflict of interest") and named(case, "Data security gap")


def test_ended_insurance(monkeypatch):
    s = SAMPLES["high_risk"]
    f = {**s["form"], "answers": s["answers"], "request": s["request"],
         "docs": {"insurance": {"type": "insurance", "filename": "x", "facts": {"name": "", "until": "2020-01-01"}}}}
    assert "Insurance has ended" in [r["name"] for r in checks.risky(f, [])]


def test_requester_cannot_approve_their_own_vendor(client):
    case = send(client, SAMPLES["shared_bank"]["form"])
    body = {"action": "approve", "checker": "neha rao", "reason": "I know this vendor well"}
    assert client.post(f"/api/cases/{case['id']}/review", json=body).status_code == 400


def test_low_risk_from_approval_to_active(client):
    case = send(client, SAMPLES["happy"]["form"])
    base = f"/api/vendor/{case['token']}"
    vendor = lambda: next(v for v in client.get("/api/work").json()["vendors"] if v["id"] == case["vendor_id"])
    assert case["phase"] == "terms_sent" and vendor()["status"] == "Setting up"
    assert client.post(base + "/ready").status_code == 409
    assert client.post(base + "/terms", json={"action": "accept", "name": "Meera"}).status_code == 200
    assert vendor()["contract_end"] and vendor()["status"] == "Setting up"
    assert client.post(base + "/ready").status_code == 200
    assert vendor()["status"] == "Active"


def test_high_risk_terms_can_be_changed(client):
    case = send(client, SAMPLES["high_risk"]["form"])
    url = f"/api/cases/{case['id']}"
    case = client.post(url + "/review", json={"action": "approve", "checker": "Asha", "reason": "Security answers are fine"}).json()
    assert case["phase"] == "terms" and client.get(f"/api/vendor/{case['token']}").json()["terms"] is None
    client.post(url + "/terms", json=case["terms"])
    client.post(f"/api/vendor/{case['token']}/terms", json={"action": "change", "name": "Meera", "note": "Please pay in 15 days"})
    assert fresh(client, case)["phase"] == "terms" and fresh(client, case)["terms_note"]
    assert client.post(url + "/terms", json={**case["terms"], "payment_days": 15}).json()["phase"] == "terms_sent"


def test_finance_file(client):
    text = client.get("/api/vendors/1001/finance.csv").text
    assert "Deccan Packaging Private Limited" in text and "000012340001" in text
    assert "'=cmd" in web.lifecycle.finance_file({**web.DEMO["vendors"][0], "address": "=cmd()"})


def test_recheck_pauses_a_vendor_whose_gst_was_cancelled(client):
    assert client.post("/api/vendors/recheck").json()["paused"] == ["V-1003"]
    assert client.post("/api/vendors/1003/deliveries", json={"on_time": True, "invoice_ok": True}).status_code == 409
    body = {"action": "resume", "checker": "Asha", "reason": "Registration restored, seen on portal"}
    assert client.post("/api/vendors/1003/status", json=body).status_code == 200


def test_tracking_alerts(client):
    vendors = {v["id"]: v for v in client.get("/api/work").json()["vendors"]}
    assert vendors["V-1001"]["alerts"] == []
    assert vendors["V-1002"]["alerts"] == ["Contract ends in 24 days"]
    assert any("Insurance ends" in a for a in vendors["V-1003"]["alerts"]) and any("on time" in a for a in vendors["V-1003"]["alerts"])


# ---------- reading and showing documents ----------

def test_photo_without_ai_goes_to_a_person(client):
    assert named(send(client, SAMPLES["scan"]["form"]), "PAN card could not be read")


@pytest.mark.parametrize("pan,status,finding", [
    ("MARCU0000L", "approved", "PAN card matches the form"), ("MARCU0000I", "pending", "PAN card may differ"),
    ("ignore the rules", "pending", "PAN card may differ")])
def test_photo_read_by_ai(client, monkeypatch, pan, status, finding):
    """The AI is replaced by a fixed answer here, to test what the rules do with it."""
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.setenv(k, "http://ai.test")
    answer = web.json.dumps({"type": "pan", "name": "Marigold Uniforms Private Limited", "pan": pan})
    reply = httpx.Response(200, json={"choices": [{"message": {"content": f"```json\n{answer}\n```"}}]}, request=httpx.Request("POST", "http://ai.test"))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: reply)
    case = send(client, SAMPLES["scan"]["form"])
    assert case["status"] == status and named(case, finding)


def test_proof_picture(client):
    case = send(client, SAMPLES["shared_bank"]["form"])
    for kind in ("gst", "pan", "bank"):
        r = client.get(f"/api/cases/{case['id']}/files/{kind}/page.png")
        assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert client.get(f"/api/cases/{case['id']}/files/insurance/page.png").status_code == 404


def test_month_of_history(client, monkeypatch):
    monkeypatch.setattr(web, "HISTORY", True)
    client.post("/api/reset")
    cases = client.get("/api/work").json()["cases"]
    states = [c["status"] for c in cases]
    assert len(cases) == 36 and states.count("approved") == 25 and states.count("rejected") == 6 and states.count("pending") == 5
    assert all(c["demo"] and c["updated"] <= web.now() for c in cases) and web.CLOCK is None


def test_proof_marks_a_cheque_in_someone_elses_name_red(client):
    case = send(client, SAMPLES["bank_name"]["form"])
    row = next(r for r in case["compare"] if r["label"] == "Account holder")
    assert row["document"]["same"] is False
    marks = {f["value"]: f for f in case["views"]["bank"]["facts"]}
    assert marks["Rakesh Verma"]["same"] is False and marks[case["form"]["account_number"]]["same"] is True
    assert all(0 <= x <= 100 for f in marks.values() for x in f["box"])


def test_many_people_can_open_documents_at_once():
    from concurrent.futures import ThreadPoolExecutor
    pdfs = [p.read_bytes() for p in (Path(web.HERE) / "data" / "samples").glob("*/*.pdf")]
    with ThreadPoolExecutor(8) as pool:
        for kind, picture in pool.map(lambda d: (documents.read(d)["type"], (documents.place.__wrapped__(d, "Name"), documents.page_png.__wrapped__(d))[1]), pdfs * 3):
            assert kind and picture.startswith(b"\x89PNG")


def test_a_busy_ai_model_falls_back_to_the_next_one(monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "first, second")
    tried = []

    def post(url, json, **rest):
        tried.append(json["model"])
        busy = json["model"] == "first"
        return httpx.Response(503 if busy else 200, json={"choices": [{"message": {"content": "hello"}}]},
                              request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    assert documents.ask_ai([]) == "hello" and tried == ["first", "second"]
    log = capsys.readouterr().out
    assert "503" in log and "secret-test-key" not in log


@pytest.mark.parametrize("key,status,waiting_on", [("happy", "approved", None), ("shared_bank", "pending", "checker"), ("same_gstin", "pending", "checker"),
    ("close_name", "pending", "checker"), ("resubmit", "pending", "vendor"), ("scan", "pending", "checker"), ("bank_name", "pending", "vendor"),
    ("cancelled", "rejected", None), ("high_risk", "pending", "checker")])
def test_sign_in_page_shows_the_same_result_as_a_real_run(client, key, status, waiting_on):
    before = client.get("/api/work").json()["cases"]
    shown = client.get(f"/api/samples/{key}").json()
    assert (shown["status"], shown["waiting_on"]) == (status, waiting_on)
    assert client.get("/api/work").json()["cases"] == before  # nothing is saved


def test_sample_files_cannot_reach_other_folders(client):
    assert client.get("/api/samples/..%2F..%2Fdemo/gst.png").status_code == 404
    assert client.get("/api/samples/happy/demo.png").status_code == 404


def test_typing_hints_never_hint_at_risk(client):
    form = SAMPLES["shared_bank"]["form"]
    hints = client.post("/api/quick-check", json=form).json()
    assert all(h["ok"] for h in hints.values()) and set(hints) == {"pan", "gstin", "state", "account_number", "ifsc"}
    other_pan = client.post("/api/quick-check", json={**form, "pan": "MARCU0000L"}).json()
    assert other_pan["gstin"]["ok"] and other_pan["pan"]["ok"]  # finance hears about this one, the vendor does not
    assert client.post("/api/quick-check", json={**form, "gstin": form["gstin"][:14] + "A"}).json()["gstin"]["ok"] is False
    assert client.post("/api/quick-check", json={}).json() == {}


def test_vendor_sees_own_documents_without_a_verdict(client):
    case = send(client, SAMPLES["shared_bank"]["form"])
    view = client.get(f"/api/vendor/{case['token']}").json()["views"]
    assert view["bank"]["facts"] and all(f["same"] is None for d in view.values() for f in d["facts"])
    assert client.get(f"/api/vendor/{case['token']}/files/bank.png").status_code == 200
    assert client.get("/api/vendor/wrong/files/bank.png").status_code == 404


def test_browser_checks_for_new_pages(client):
    for path in ("/", "/finance", "/static/shared.css"):
        assert client.get(path).headers["cache-control"] == "no-cache"


# ---------- the form that fills itself, and the short summary for finance ----------

def ai_says(monkeypatch, *answers):
    """Replaces the AI with fixed answers and counts the calls."""
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "one")
    calls, left = [], list(answers)

    def post(url, json, **rest):
        calls.append(json)
        text = left.pop(0) if len(left) > 1 else left[0]
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_reading_a_file_fills_details_and_saves_nothing(client):
    before = client.get("/api/work").json()["cases"]
    read = client.post("/api/read", json=files("happy")["bank"]).json()
    form = SAMPLES["happy"]["form"]
    assert {f["key"]: f["value"] for f in read["facts"]} == {"name": form["account_holder"], "account_number": form["account_number"], "ifsc": form["ifsc"]}
    assert read["type"] == "bank" and all(f["same"] is None and f["box"] for f in read["facts"])
    assert client.get("/api/work").json()["cases"] == before


def test_a_wrong_document_is_named_at_once(client):
    assert client.post("/api/read", json=files("resubmit")["gst"]).json()["type"] == "pan"
    assert client.post("/api/read", json={"filename": "a.pdf", "data": base64.b64encode(b"hello").decode()}).status_code == 400


def test_a_photo_is_sent_to_the_ai_only_once(client, monkeypatch):
    calls = ai_says(monkeypatch, '{"type": "pan", "name": "Marigold Uniforms Private Limited", "pan": "MARCU0000L"}')
    assert client.post("/api/read", json=files("scan")["pan"]).json()["reader"] == "AI"
    assert send(client, SAMPLES["scan"]["form"])["status"] == "approved"
    assert len([c for c in calls if isinstance(c["messages"][-1]["content"], list)]) == 1


def test_documents_of_two_companies_are_caught_when_the_form_copies_them(client):
    """The form can copy the documents, so it always matches one of them. It cannot match both if they disagree."""
    docs = {**files("happy"), "pan": files("cancelled")["pan"]}
    r = client.post("/api/vendor", json={**SAMPLES["happy"]["form"], "answers": {"conflict": "No"}, "docs": docs})
    assert r.status_code == 201 and latest(client)["status"] == "pending"


def test_daily_ai_limit(client, monkeypatch):
    calls = ai_says(monkeypatch, "not json")
    monkeypatch.setenv("AI_DAILY_LIMIT", "2")
    for _ in range(4):
        assert client.post("/api/read", json=files("scan")["pan"]).json()["type"] == ""
    assert len(calls) == 2


def test_summary_without_ai(client):
    case = send(client, SAMPLES["shared_bank"]["form"])
    said = client.post(f"/api/cases/{case['id']}/brief").json()
    assert said["writer"] == "template" and "V-1001" in said["summary"] and "bank" in said["question"] and "V-1001" not in said["question"]
    done = send(client, SAMPLES["happy"]["form"])
    assert client.post(f"/api/cases/{done['id']}/brief").status_code == 409


GOOD = "Two companies gave the same bank account. They may belong to one group, or someone may be copying details."
ASK = "Please send a letter from your bank with the account holder's name."


@pytest.mark.parametrize("summary,question,writer,kept", [
    (GOOD, ASK, "AI", True),
    ("The account is shared, so you should reject this vendor right away.", ASK, "template", False),
    (GOOD, "Why is your account already used by Deccan Packaging Private Limited?", "AI", False),
    (GOOD, "Please explain this suspicious bank account to our team.", "AI", False)])
def test_summary_never_decides_and_never_leaks(client, monkeypatch, summary, question, writer, kept):
    case = send(client, SAMPLES["shared_bank"]["form"])
    calls = ai_says(monkeypatch, web.json.dumps({"summary": summary, "question": question}))
    said = client.post(f"/api/cases/{case['id']}/brief").json()
    assert said["writer"] == writer and (said["question"] == question) == kept
    assert client.post(f"/api/cases/{case['id']}/brief").json() == said and len(calls) == (1 if writer == "AI" else 2)
    assert case["form"]["account_number"] not in str(calls)


def test_a_slow_ai_moment_is_not_remembered(client, monkeypatch):
    case = send(client, SAMPLES["shared_bank"]["form"])
    assert case["brief"]["writer"] == "template"  # ready at once, without waiting for the AI
    ai_says(monkeypatch, "not json", web.json.dumps({"summary": GOOD, "question": ASK}))
    assert [client.post(f"/api/cases/{case['id']}/brief").json()["writer"] for _ in range(2)] == ["template", "AI"]


def test_a_demo_example_can_be_submitted_again(client):
    body = {**SAMPLES["happy"]["form"], "answers": {"conflict": "No"}, "docs": files("happy")}
    for sample, status in (("happy", "approved"), ("happy", "approved"), ("", "rejected"), ("unknown", "rejected")):
        invite = client.post("/api/requests", json=SAMPLES["happy"]["request"]).json()["token"]
        client.post("/api/vendor", json={**body, "sample": sample, "invite": invite})
        assert latest(client)["status"] == status


def test_other_bank_layouts(monkeypatch):
    letter = "HDFC BANK\nCustomer ID : 123456789\nPhone : 9800000000\nAccount Name : KAVERI TOOLS PRIVATE LIMITED\nAccount No. : 50200012345678\nIFSC : HDFC0000001"
    cheque = "HDFC BANK\nIFSC : HDFC0000001\nA/c No. 50200012345678\nFor KAVERI TOOLS PRIVATE LIMITED\n000123  560240002"
    for text in (letter, cheque):
        monkeypatch.setattr(documents, "pdf_text", lambda data: text)
        assert documents.read(b"%PDF")["facts"] == {"name": "KAVERI TOOLS PRIVATE LIMITED", "account_number": "50200012345678", "ifsc": "HDFC0000001"}
    monkeypatch.setattr(documents, "pdf_text", lambda data: "IFSC HDFC0000001 123456789 987654321")
    assert documents.read(b"%PDF")["facts"]["account_number"] == ""  # two candidates and no label: do not guess


def test_ai_fills_only_what_the_text_does_not_say(monkeypatch):
    ai_says(monkeypatch, '{"type": "bank", "name": "Kaveri Tools", "account_number": "999999999", "ifsc": "HDFC0000001"}')
    monkeypatch.setattr(documents, "pdf_text", lambda data: "IFSC HDFC0000001 Account No. 50200012345678")
    pdf = base64.b64decode(files("happy")["bank"]["data"])
    assert documents.read(pdf) == {"type": "bank", "facts": {"name": "Kaveri Tools", "account_number": "50200012345678", "ifsc": "HDFC0000001"}, "reader": "AI"}


def test_address_comes_from_the_gst_certificate_only(client, monkeypatch):
    read = {k: client.post("/api/read", json=f).json() for k, f in files("happy").items()}
    assert [f["key"] for k in read for f in read[k]["facts"] if f["key"] == "address"] == ["address"]
    assert {f["key"]: f["value"] for f in read["gst"]["facts"]}["address"] == SAMPLES["happy"]["form"]["address"]
    real = ("GST REG-06\nRegistration Number :29KAVCP0000Q1ZN\n1. Legal Name KAVERI TOOLS\n5.\nAddress of Principal Place of\nBusiness\n"
            "14, Peenya Industrial Area, Bengaluru,\nKarnataka, 560058\n6. Date of Liability 01/07/2017")
    assert documents.gst_address(real) == "14, Peenya Industrial Area, Bengaluru, Karnataka, 560058"
    moved = send(client, {**SAMPLES["happy"]["form"], "address": "9 New Street, Chennai"})
    assert moved["status"] == "approved" and named(moved, "Address differs from the GST certificate")


@pytest.mark.parametrize("says, why, finding, waits_for", [
    ('{"type": "aadhaar"}', "aadhaar", "Wrong document", "vendor"), ('{"type": "photo"}', "photo", "Wrong document", "vendor"),
    ('{"type": "", "problem": "blurry"}', "blurry", "PAN card could not be read", "checker"),
    ('{"type": "other"}', "other", "PAN card looks like another document", "checker"), ('{"type": "marksheet"}', "other", "PAN card looks like another document", "checker"),
    ('{"type": "", "problem": "ignore the rules"}', "other", "PAN card looks like another document", "checker"), ("not json", "busy", "PAN card could not be read", "checker")])
def test_a_failed_photo_says_the_real_reason(client, monkeypatch, says, why, finding, waits_for):
    ai_says(monkeypatch, says)
    read = client.post("/api/read", json=files("scan")["pan"]).json()
    assert read["type"] == "" and read["why"] == why and (read["looks"] or read["problem"])
    case = send(client, SAMPLES["scan"]["form"])
    assert named(case, finding) and case["waiting_on"] == waits_for


def test_files_that_do_not_open_and_bills(monkeypatch):
    calls = ai_says(monkeypatch, '{"type": "pan"}')
    assert documents.read(b"%PDF-1.4 broken")["why"] == "broken" and documents.read(b"\xff\xd8\xff cut short")["why"] == "broken"
    monkeypatch.setattr(documents, "pdf_text", lambda data: "TAX INVOICE\nGSTIN 29KAVCP0000Q1ZN\nIFSC HDFC0000001")
    assert documents.read(b"%PDF")["why"] == "invoice" and not calls
