# VendorProof: vendor onboarding with the proof on screen

**Live demo:** https://vendorproof-k16v.onrender.com (free hosting, so it sleeps when nobody uses it: the first load can take a minute, and if you see an error page, refresh)

A vendor applies and uploads documents. The process checks everything and answers **approved**, **pending** or **rejected**, with visible reasons. If something can be fixed, the vendor is told exactly what. If something needs judgement, a person in finance decides with the document on screen.

The first page is a demo sign-in: choose **vendor** or **finance**. There is no password. Beside it, one sample case runs as a slide show of the five checks. Click a check or a box on the document to stop and read it. The vendor page opens with empty boxes and the sample papers of a demo company beside them: click or drag them in, and they are really read on the spot. The other eight examples are in its **Demo data** menu, and **Start empty** lets you use your own made-up files.

Every box on a document, reason, number, chart bar and table row opens the thing it is about.

## The six onboarding steps
1. **Request and screening:** someone inside the company says why they need the vendor. The name is screened and a risk level is set.
2. **Documents and tax:** the vendor adds the documents first, and the form fills itself from them. They check it, correct it and confirm. The vendor uploads a GST certificate, PAN card and cancelled cheque. High-risk vendors also upload insurance.
3. **Risk and compliance:** the checks below run, and finance decides the held cases.
4. **Contract and terms:** low-risk vendors get standard terms. High-risk terms are reviewed first. The vendor can accept or ask for a change.
5. **Setup and training:** the vendor record and finance file are made, and the vendor confirms the invoicing rules. Payments stay off until then.
6. **Ongoing tracking:** delivery score, contract and insurance dates, and a re-check that pauses payments if the GST registration is cancelled.

## How a case is checked
**Details, Numbers, Documents, Red flags, Decision.** Is everything there, are the numbers real, do the documents agree, are there warning signs, and who decides. The strictest finding wins: reject, then hold, then fix, then approve.

| Finding | Result | Who acts next |
|---|---|---|
| Nothing wrong | Approved | Vendor accepts the terms |
| The vendor can fix it | Pending | Vendor corrects it, and the same case continues |
| Needs judgement | Pending | Finance approves, rejects or asks, and must give a reason |
| GST cancelled, banned, or already a vendor | Rejected | Nobody |

## Choices behind it
- **Rules decide, AI reads and explains.** AI copies details from photos and scans, rewords the request for corrections, and sums up a held case for finance with a question for the vendor. It never says approve or reject: a summary that does is thrown away, and so is a question that would reveal why the case is held. The same rules then check whatever it read. A mismatch in something AI read goes to a person, because the AI may have misread it.
- **A form that copies the documents proves nothing by itself.** So the form is compared with every document, which means documents of two different companies can never all match. The GST register and bank lookups are independent of both.
- **The maker cannot be the checker.** Whoever requested a vendor cannot approve it.
- **The address comes from the GST certificate, never the PAN card.** A PAN card can carry a home address. If the vendor types another address, finance sees a note, not a hold.
- **A failed file says why.** Another kind of document, a blurred photo, a locked PDF and a busy AI each get their own message. A wrong document we recognise goes back to the vendor. An unclear file, or a readable one we do not recognise, goes to a person, because it can be a real paper in an unusual layout.
- **A held vendor gets a neutral message.** The real reason stays inside the company. The hints while typing are only about format, so they reveal nothing either.
- **If a run breaks, a person gets the case.** An error can never approve a vendor.

## What is real and what is simulated
- **Real:** format rules, the GSTIN check character, PDF reading, and the bank branch list ([razorpay/ifsc](https://github.com/razorpay/ifsc), MIT licence).
- **Simulated:** the GST register, bank account owner and watchlist lookups, in `data/simulated_lookups.json`. Production would use paid data providers.
- **Demo records:** the month of history is invented, but it went through the same checks. It is labelled in the app.
- **Not sent:** messages appear on the vendor's page. No email goes out.
- **Demo examples can be repeated:** copies of the same example are not counted as duplicates of each other. Any other second application is.
- All companies are invented. Every PAN uses the digits 0000.

## Run it
On Windows, double-click `start.bat`. It opens http://127.0.0.1:8010. On other systems:
```
pip install -r requirements.txt
uvicorn app:app --port 8010
```
Tests: `pip install pytest`, then `python -m pytest`.

**Optional AI:** on Windows, copy your Google Gemini key and double-click `save-key.bat`, then start the app again. On other systems, set `LLM_API_KEY` as an environment variable. For another provider with an OpenAI-style chat endpoint, also set `LLM_BASE_URL` and `LLM_MODEL` (one model, or several separated by commas: the next is tried when one is busy). Without a key, photos and scans go to a person. AI calls stop at 300 a day (`AI_DAILY_LIMIT`), and the process then works as it does without a key. The count starts again when the app restarts.

## Limits
- The sign-in is for the demo. Production needs real accounts.
- A PDF that matches the form can still be forged. That is why the bank and GST lookups matter.
- Data is cleared when the app restarts.
- Two open applications are compared with approved vendors, not with each other.
