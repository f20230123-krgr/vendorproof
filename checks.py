"""The five stages. Plain rules only: the same input always gives the same answer.

Every check returns one of five results:
  pass    the detail is fine
  info    worth knowing, changes nothing
  fix     the vendor must correct something
  hold    a person (the checker) must look at it
  reject  we cannot work with this vendor
"""
import json
import re
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import lifecycle
from documents import DOCS, OTHER, PROBLEM

DATA = Path(__file__).parent / "data"
IFSC = json.loads((DATA / "IFSC.json").read_text())             # real list of bank branches
BANKS = json.loads((DATA / "banknames.json").read_text())       # real list of bank names
REGISTER = json.loads((DATA / "simulated_lookups.json").read_text())  # made-up GST and bank answers


STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}

FIELDS = {
    "legal_name": "Company legal name", "address": "Address", "state": "State", "pan": "PAN",
    "gstin": "GSTIN", "account_holder": "Bank account holder name",
    "account_number": "Bank account number", "ifsc": "IFSC", "email": "Contact email",
}


def result(name, outcome, detail, ask=None, source="rule", fields=()):
    """`detail` is for our team. `ask` is the only text the vendor is ever shown, and `fields` is what they may correct."""
    return {"name": name, "result": outcome, "detail": detail, "ask": ask, "source": source, "fields": list(fields)}


# ---------- small helpers ----------

def clean(form):
    out = {k: " ".join(str(form.get(k) or "").split()) for k in FIELDS}
    for k in ("pan", "gstin", "ifsc", "account_number"):
        out[k] = out[k].replace(" ", "").upper()
    return out


def gstin_check_character(first14):
    """The 15th character is computed from the first 14, so most typing mistakes are caught."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, c in enumerate(first14):
        product = chars.index(c) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return chars[(36 - total % 36) % 36]


def full_name(name):
    name = re.sub(r"[^A-Z0-9 ]", " ", name.upper().replace("&", " AND ").replace("M/S", " "))
    words = {"PVT": "PRIVATE", "LTD": "LIMITED", "CO": "COMPANY"}
    return " ".join(words.get(w, w) for w in name.split())


def base_name(name):
    return re.sub(r"\b(PRIVATE|LIMITED|LLP)\b", "", full_name(name)).strip()


def compare_names(a, b):
    """same: identical once Pvt/Ltd are spelled out. close: a person should decide. different."""
    if full_name(a) == full_name(b):
        return "same"
    if base_name(a) == base_name(b):
        return "close"
    return "close" if SequenceMatcher(None, base_name(a), base_name(b)).ratio() >= 0.85 else "different"


def same_address(a, b):
    return re.sub(r"[^A-Z0-9]", "", a.upper()) == re.sub(r"[^A-Z0-9]", "", b.upper())


def bank_branch_exists(ifsc):
    codes = IFSC.get(ifsc[:4], [])
    branch = ifsc[5:]
    return branch in codes or (branch.isdigit() and int(branch) in codes)


# ---------- the stages ----------

def complete(f, vendors):
    out = []
    for key, label in FIELDS.items():
        if not f[key]:
            out.append(result(label, "fix", f"{label} is missing.", f"Please provide your {label}.", fields=[key]))
    needed = lifecycle.needs(f["request"])
    for key in needed["questions"]:
        if f["answers"].get(key) not in ("Yes", "No"):
            out.append(result("Question not answered", "fix", lifecycle.QUESTIONS[key], f"Please answer: {lifecycle.QUESTIONS[key]}",
                              fields=[key]))
    for kind in needed["docs"]:
        label = DOCS[kind]
        if kind not in f["docs"]:
            out.append(result(label, "fix", f"{label} was not uploaded.", f"Please upload your {label}.", fields=[kind + "_doc"]))
    return out or [result("Everything is there", "pass", f"All {len(FIELDS)} details and {len(needed['docs'])} documents were given.")]


def valid(f, vendors):
    out = []
    if f["pan"]:
        ok = re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", f["pan"])
        out.append(result("PAN format", "pass", "5 letters, 4 digits, 1 letter.") if ok else
                   result("PAN format", "fix", f"{f['pan']} is not a valid PAN format.",
                          "Your PAN should have 5 letters, 4 digits and 1 letter. Please check it.", fields=["pan"]))
    if f["gstin"]:
        g = f["gstin"]
        ask = "Your GSTIN does not look right. Please copy all 15 characters from your GST certificate."
        if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g) or g[:2] not in STATES:
            out.append(result("GSTIN format", "fix", f"{g} is not a valid GSTIN format.", ask, fields=["gstin"]))
        elif gstin_check_character(g[:14]) != g[14]:
            out.append(result("GSTIN check character", "fix",
                              "The last character does not fit the other 14, so there is a typing mistake.", ask, fields=["gstin"]))
        else:
            out.append(result("GSTIN format", "pass", "15 characters, and the check character is correct."))
    if f["account_number"]:
        ok = re.fullmatch(r"\d{9,18}", f["account_number"])
        out.append(result("Account number format", "pass", "9 to 18 digits.") if ok else
                   result("Account number format", "fix", "An account number should be 9 to 18 digits.",
                          "Your bank account number should be 9 to 18 digits. Please check it.", fields=["account_number"]))
    if f["ifsc"]:
        ok = re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", f["ifsc"]) and bank_branch_exists(f["ifsc"])
        out.append(result("Bank branch exists", "pass", f"{f['ifsc']} is a real branch of "
                          f"{BANKS.get(f['ifsc'][:4], f['ifsc'][:4])}.", source="real data") if ok else
                   result("Bank branch exists", "fix", f"{f['ifsc']} is not in the list of bank branches.",
                          "We could not find your IFSC. Please copy it from your cheque book or bank app.",
                          source="real data", fields=["ifsc"]))
    if f["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]):
        out.append(result("Email format", "fix", f"{f['email']} is not an email address.",
                          "Please give a valid contact email.", fields=["email"]))
    if f["state"] and f["state"] not in STATES.values():
        out.append(result("State", "fix", f"{f['state']} is not a known state.", "Please choose your state.", fields=["state"]))
    for kind, doc in f["docs"].items():
        label = DOCS[kind]
        if doc["type"] == kind:
            out.append(result(f"{label} is the right document", "pass", f"Read {doc['filename']}" + (" with AI, because it is a photo or scan." if doc["reader"] == "AI" else "."), source="document"))
        elif doc["type"]:
            out.append(result("Wrong document", "fix", f"{doc['filename']} was uploaded as the {label}, but it is a {DOCS[doc['type']]}.",
                              f"The file uploaded as your {label} looks like a {DOCS[doc['type']]}. Please upload the right one.",
                              source="document", fields=[kind + "_doc"]))
        elif doc.get("why") == "other":  # it could be a real one in an unusual layout, so a person looks before we call it wrong
            out.append(result(f"{label} looks like another document", "hold", f"{doc['filename']} can be read, but it does not look like a {label}. "
                              "Open it and compare it by eye.", source="document"))
        elif doc.get("why") in OTHER:
            out.append(result("Wrong document", "fix", f"{doc['filename']} was uploaded as the {label}, but it looks like {OTHER[doc['why']]}.",
                              f"The file uploaded as your {label} looks like {OTHER[doc['why']]}. Please upload your {label}.",
                              source="document", fields=[kind + "_doc"]))
        elif doc.get("why") in ("locked", "broken"):  # a person could not open it either
            out.append(result(f"{label} does not open", "fix", f"{doc['filename']}: {PROBLEM[doc['why']]}",
                              f"{PROBLEM[doc['why']]} Please upload your {label} again as a file that opens without a password.",
                              source="document", fields=[kind + "_doc"]))
        else:
            seen = PROBLEM[doc["why"]] if doc.get("why") in ("blurry", "dark", "cut") else "It has no readable text. It may be a photo or scan."
            out.append(result(f"{label} could not be read", "hold", f"{doc['filename']}: {seen} "
                              "Open it and compare it by eye.", source="document"))
    return out or [result("Nothing to check", "info", "No values were given.")]


def consistent(f, vendors):
    out = []
    g = f["gstin"]
    out.append(result("PAN inside GSTIN", "pass", "Characters 3 to 12 of the GSTIN are this PAN.")
               if g[2:12] == f["pan"] else
               result("PAN inside GSTIN", "hold",
                      f"The GSTIN contains PAN {g[2:12]}, but the vendor gave {f['pan']}. "
                      "The GSTIN may belong to someone else."))
    out.append(result("State matches GSTIN", "pass", f"Code {g[:2]} is {f['state']}.")
               if STATES[g[:2]] == f["state"] else
               result("State matches GSTIN", "fix", f"Code {g[:2]} is {STATES[g[:2]]}, but the address says {f['state']}.",
                      f"Your GSTIN is registered in {STATES[g[:2]]}, but your address is in {f['state']}. "
                      "Please send the GSTIN and address for the same state.", fields=["gstin", "state", "address", "gst_doc"]))
    if full_name(f["legal_name"]).endswith("LIMITED") and f["pan"][3] != "C":
        out.append(result("PAN type", "hold", f"The name says it is a limited company, but the 4th letter of the PAN is "
                          f"{f['pan'][3]}. Companies have C."))

    # Do the uploaded documents say the same as the form?
    for kind, doc in f["docs"].items():
        if doc["type"] != kind:
            continue
        facts, label = doc["facts"], DOCS[kind]
        keys = {"gst": ["gstin"], "pan": ["pan"], "bank": ["account_number", "ifsc"], "insurance": []}[kind]
        wrong = [k for k in keys if facts[k] != f[k]]
        names = compare_names(facts["name"], f["account_holder" if kind == "bank" else "legal_name"])
        if wrong:
            text = " and ".join(FIELDS[k] for k in wrong)
            if doc["reader"] == "AI":  # AI can misread a character, so a person compares before we bother the vendor
                out.append(result(f"{label} may differ", "hold", " ".join(f"{FIELDS[k]}: the form says {f[k]}, AI read "
                                  f"{facts[k] or 'nothing clear'}." for k in wrong), source="document"))
            else:
                out.append(result(f"{label} number differs", "fix", " ".join(f"{FIELDS[k]}: the form says {f[k]}, the document says "
                                  f"{facts[k] or 'nothing we could read'}." for k in wrong),
                                  f"The {text} you typed is different from your {label}. Please correct whichever is wrong.",
                                  source="document", fields=[*wrong, kind + "_doc"]))
        if names != "same":
            out.append(result(f"{label} name differs", "hold", f"The document says \"{facts['name'] or 'no name we could read'}\".",
                              source="document"))
        if facts.get("address") and not same_address(facts["address"], f["address"]):  # an office can move, so this is only a note
            out.append(result("Address differs from the GST certificate", "info", f"The certificate says \"{facts['address']}\".", source="document"))
        if not wrong and names == "same":
            out.append(result(f"{label} matches the form", "pass", "Same name." if kind == "insurance" else "Same name and number.", source="document"))

    # Who does the GST register say this number belongs to?
    gst = REGISTER["gst"].get(g)
    if not gst:
        out.append(result("GST register name", "hold", "Not in our simulated register. Look it up on the GST portal.",
                          source="simulated"))
    else:
        match = compare_names(f["legal_name"], gst["legal_name"])
        text = {"same": "Registered to the same name.",
                "close": f"Registered to \"{gst['legal_name']}\", close to \"{f['legal_name']}\" but not the same. "
                         "They can be two different legal businesses.",
                "different": f"Registered to \"{gst['legal_name']}\", not \"{f['legal_name']}\"."}[match]
        out.append(result({"same": "GST register name", "close": "GST register name is not exact",
                           "different": "GSTIN registered to another name"}[match], "pass" if match == "same" else "hold", text,
                          source="simulated"))

    # Who does the bank say owns the account?
    owner = REGISTER["bank"].get(f"{f['ifsc']}/{f['account_number']}")
    if not owner:
        out.append(result("Bank account owner", "hold", "The simulated bank lookup has no answer for this account. "
                          "Confirm the owner before paying.", source="simulated"))
    else:
        match = compare_names(f["legal_name"], owner)
        if match == "same":
            out.append(result("Bank account owner", "pass", "The bank's name for this account is the company name.",
                              source="simulated"))
        elif match == "close":
            out.append(result("Bank account name is not exact", "hold", f"The bank says \"{owner}\", close to "
                              f"\"{f['legal_name']}\" but not the same.", source="simulated"))
        else:
            out.append(result("Bank account in another name", "fix", f"The bank says \"{owner}\", not \"{f['legal_name']}\".",
                              "Please give a bank account held in your company's registered name.", source="simulated",
                              fields=["account_holder", "account_number", "ifsc", "bank_doc"]))
        if compare_names(f["account_holder"], owner) != "same":
            out.append(result("Account holder was misstated", "hold", f"The vendor wrote \"{f['account_holder']}\" as the account "
                              f"holder, but the bank says \"{owner}\".", source="simulated"))
    return out


def risky(f, vendors):
    out = []
    level, why = lifecycle.risk(f["request"])
    out.append(result("Low risk level", "pass", f"Short path: {why[0]}.") if level == "Low" else
               result("High risk level", "hold", f"A person always signs these off, because {' and '.join(why)}."))
    if f["answers"].get("conflict") == "Yes":
        out.append(result("Possible conflict of interest", "hold", "The vendor says someone there is related to one of our employees."))
    else:
        out.append(result("No conflict of interest declared", "pass", "The vendor answered No."))
    for key, question in lifecycle.QUESTIONS.items():
        if key.startswith("sec_") and f["answers"].get(key) == "No":
            out.append(result("Data security gap", "hold", f"\"{question}\" The vendor answered No."))
    policy = f["docs"].get("insurance")
    if policy and policy["type"] == "insurance":
        until = policy["facts"]["until"]
        if not until:
            out.append(result("Insurance end date not found", "hold", "Open the certificate and check the date.", source="document"))
        elif until < date.today().isoformat():
            out.append(result("Insurance has ended", "fix", f"It ended on {until}.", "Please upload an insurance certificate that is still valid.",
                              source="document", fields=["insurance_doc"]))
        else:
            out.append(result("Insurance is valid", "pass", f"Valid until {until}.", source="document"))
    gst = REGISTER["gst"].get(f["gstin"])
    if gst:
        active = gst["status"] == "Active"
        out.append(result("GST registration active" if active else "GST registration cancelled", "pass" if active else "reject", f"Status: {gst['status']}.",
                          None if active else "Your GST registration is shown as cancelled. "
                          "You are welcome to apply again once it is active.", source="simulated"))

    listed = [w for w in REGISTER["watchlist"] if compare_names(w, f["legal_name"]) != "different"]
    out.append(result("On the watchlist", "hold", f"The name is close to \"{listed[0]}\" on the list of banned companies.",
                      source="simulated") if listed else
               result("Not on the watchlist", "pass", "No banned company has a similar name.", source="simulated"))

    same_gstin = [v for v in vendors if v["gstin"] == f["gstin"]]
    for v in same_gstin:
        if compare_names(v["legal_name"], f["legal_name"]) != "same":
            out.append(result("GSTIN used by another vendor", "hold", f"{v['id']} \"{v['legal_name']}\" already has this GSTIN. "
                              "One GSTIN belongs to one legal business, so one of them may be using the other's number.",
                              source="vendor list"))
        elif v["account_number"] == f["account_number"] and v["ifsc"] == f["ifsc"]:
            out.append(result("Already a vendor", "reject", f"Same company, GSTIN and bank account as {v['id']}. "
                              "A second record could lead to paying one bill twice.",
                              "You are already registered with us, so no new application is needed.", source="vendor list"))
        else:
            out.append(result("New bank account for a known vendor", "hold", f"{v['id']} is the same company with a different "
                              "bank account. Call the vendor on the phone number already on file before changing it.",
                              source="vendor list"))
    if not same_gstin:
        out.append(result("GSTIN is new to us", "pass", "No existing vendor has this GSTIN.", source="vendor list"))
        for v in vendors:
            if v["gstin"][2:12] == f["pan"]:
                out.append(result("Same PAN, other GSTIN", "info", f"{v['id']} has the same PAN. "
                                  "This is normal for one company with several registrations.", source="vendor list"))

    shared = [v for v in vendors if v["account_number"] == f["account_number"] and v["ifsc"] == f["ifsc"]
              and v["gstin"] != f["gstin"]]
    for v in shared:
        out.append(result("Bank account used by another vendor", "hold", f"{v['id']} \"{v['legal_name']}\" is already paid into "
                          "this account. It could be a sister company, or fraud.", source="vendor list"))
    if not shared:
        out.append(result("Bank account not shared", "pass", "No other vendor uses this account.", source="vendor list"))
    return out


STAGES = [("Details", "Is anything missing?", complete), ("Numbers", "Is each number in the right format?", valid),
          ("Documents", "Do the details agree with each other?", consistent),
          ("Red flags", "Any warning signs?", risky)]


def decide(results):
    """The strictest finding wins: reject, then hold, then fix, then approve.

    Hold comes before fix, so if something looks risky a person sees it before the vendor hears anything.
    """
    found = {r["result"] for r in results}
    if "reject" in found:
        return "rejected", None
    if "hold" in found:
        return "pending", "checker"
    if "fix" in found:
        return "pending", "vendor"
    return "approved", None


def skipped(i, stages):
    """Cross-checking half-filled or mistyped details would only give false alarms, so stages 3 and 4 wait for a clean 1 and 2."""
    return i >= 2 and any(r["result"] == "fix" for s in stages[:2] for r in s["results"])


def quick(form):
    """Hints while the vendor types. Only formats, and only what we would tell them anyway: never a hint that something looks risky."""
    names = {"PAN format": "pan", "GSTIN format": "gstin", "GSTIN check character": "gstin", "Account number format": "account_number",
             "Bank branch exists": "ifsc", "Email format": "email"}
    out = {names[r["name"]]: {"ok": r["result"] == "pass", "text": r["ask"] or r["detail"]}
           for r in valid({**form, "docs": {}}, []) if r["name"] in names}
    if out.get("gstin", {}).get("ok") and form["state"]:
        real = STATES[form["gstin"][:2]]
        out["state"] = {"ok": real == form["state"], "text": f"Your GSTIN is registered in {real}."}
    return out


def matches(form, doc):
    """For every value read from a document: is it the same as on the form? Any name must be the company's own, on the cheque too."""
    typed = {**form, "name": form["legal_name"]}
    return {key: (same_address(value, typed[key]) if key == "address" else compare_names(value, typed[key]) == "same") if key in typed else True for key, value in doc["facts"].items() if value}


def side_by_side(f):
    """The same detail from three places, so a person can spot a mismatch at a glance."""
    def fact(kind, key):
        doc = f["docs"].get(kind)
        return doc["facts"].get(key, "") if doc and doc["type"] == kind else ""

    gst = REGISTER["gst"].get(f["gstin"], {})
    owner = REGISTER["bank"].get(f"{f['ifsc']}/{f['account_number']}", "")
    rows = [("Company name", f["legal_name"], fact("gst", "name"), gst.get("legal_name", "")),
            *([("Address", f["address"], fact("gst", "address"), "")] if fact("gst", "address") else []),
            ("PAN", f["pan"], fact("pan", "pan"), f["gstin"][2:12]),
            ("GSTIN", f["gstin"], fact("gst", "gstin"), f["gstin"] if gst else ""),
            ("Account holder", f["account_holder"], fact("bank", "name"), owner),
            ("Account number", f["account_number"], fact("bank", "account_number"), ""),
            ("IFSC", f["ifsc"], fact("bank", "ifsc"), "")]

    def cell(label, typed, value):
        same = compare_names(f["legal_name"] if label == "Account holder" else typed, value) == "same" if value else None
        if label == "Address" and value:
            same = same_address(typed, value)
        return {"value": value, "same": same}
    return [{"label": label, "typed": typed, "document": cell(label, typed, doc), "register": cell(label, typed, reg)}
            for label, typed, doc, reg in rows]
