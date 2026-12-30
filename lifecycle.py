"""Everything around the checks: how risky a vendor is, the contract terms, the finance record and ongoing tracking."""
import csv
import io
from datetime import date, timedelta

from documents import DOCS

HIGH_SPEND = 1_000_000  # rupees a year; our assumption, a real company would set its own limit
WARN_DAYS = 30
GOOD_SCORE = 80

QUESTIONS = {
    "conflict": "Is anyone in your company related to one of our employees?",
    "sec_encrypt": "Do you encrypt customer data?",
    "sec_access": "Is access to customer data limited to people who need it?",
    "sec_breach": "Will you tell us about a data breach within 72 hours?",
}
RULES = ["Put our purchase order number on every invoice.", "Send one PDF invoice per order through this page or to accounts payable.",
         "Tell us before you change your bank account. We will call you to confirm it."]


def risk(request):
    """Low-risk vendors take the short path. High-risk ones give more proof and always need a person's sign-off."""
    if not request:
        return "High", ["nobody in the company requested this vendor"]
    why = []
    if request["spend"] >= HIGH_SPEND:
        why.append(f"yearly spend is Rs {request['spend']:,}, at or above the Rs {HIGH_SPEND:,} limit")
    if request["data_access"]:
        why.append("they will handle customer data")
    return ("High", why) if why else ("Low", ["spend is below the limit and they handle no customer data"])


def needs(request):
    """Which documents and questions this vendor gets."""
    high = bool(request) and risk(request)[0] == "High"
    return {"docs": [k for k in DOCS if k != "insurance" or high],
            "questions": [q for q in QUESTIONS if q == "conflict" or (request and request["data_access"])]}


def standard_terms(request):
    high = risk(request)[0] == "High"
    return {"price": "As agreed on each purchase order", "payment_days": 30, "delivery": "Within 7 days of the order",
            "service": "At least 95% of deliveries on time" if high else "At least 90% of deliveries on time", "months": 12}


def finance_file(v):
    """A one-row CSV that a finance system can import."""
    row = {"vendor_id": v["id"], "legal_name": v["legal_name"], "pan": v["pan"], "gstin": v["gstin"], "address": v["address"],
           "state": v["state"], "email": v["email"], "account_holder": v["account_holder"], "account_number": v["account_number"],
           "ifsc": v["ifsc"], "payment_days": (v.get("terms") or {}).get("payment_days", ""), "contract_end": v.get("contract_end") or ""}
    # A leading = + - @ would run as a formula when the file is opened in a spreadsheet.
    safe = {k: "'" + str(x) if str(x)[:1] in "=+-@" and str(x) else x for k, x in row.items()}
    out = io.StringIO()
    writer = csv.DictWriter(out, safe)
    writer.writeheader()
    writer.writerow(safe)
    return out.getvalue()


def days_from_today(days):
    return (date.today() + timedelta(days=days)).isoformat()


def tracking(v):
    """The scorecard and what needs attention for one vendor."""
    events, alerts = v.get("events", []), []
    share = lambda key: round(100 * sum(e[key] for e in events) / len(events)) if events else None
    score = {"deliveries": len(events), "on_time": share("on_time"), "invoice_ok": share("invoice_ok")}
    if v["status"] == "Paused":
        alerts.append("Payments paused: " + v["pause_reason"])
    for key, label in (("insurance_until", "Insurance"), ("contract_end", "Contract")):
        if v.get(key):
            left = (date.fromisoformat(v[key]) - date.today()).days
            if left < 0:
                alerts.append(f"{label} ended on {v[key]}")
            elif left <= WARN_DAYS:
                alerts.append(f"{label} ends in {left} days")
    if len(events) >= 3:
        if score["on_time"] < GOOD_SCORE:
            alerts.append(f"Only {score['on_time']}% of deliveries were on time")
        if score["invoice_ok"] < GOOD_SCORE:
            alerts.append(f"Only {score['invoice_ok']}% of invoices were correct")
    return {"score": score, "alerts": alerts}
