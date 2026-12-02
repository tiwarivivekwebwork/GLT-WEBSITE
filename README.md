# Global Legal Translations (GLT)

**Stack:** Python (FastAPI) · React + TypeScript · MongoDB

## Run it — you only add the API key

1. Open `.env` in this folder and paste your Gemini key: `GEMINI_API_KEY=your-key` (free key: https://aistudio.google.com/apikey)
2. Start everything (database included): `docker compose up --build`
3. Open **http://localhost:8000**

Without Docker: run `./start.sh` (Mac/Linux) or `start.bat` (Windows). This needs MongoDB on `localhost:27017` (or set `MONGODB_URI` in `.env`).
Dev mode with hot reload: `uvicorn app.main:app --reload` in `backend/` and `npm run dev` in `frontend/` (http://localhost:5173).

## What's in it

**Landing page** with a **Sign in** dropdown offering four sign-ins: **Customer**, and three professional types — **Certified Translator**, **Court Certified Translator** and **Advocate Translator** (each also has Create account). **Sign-up is e-mail verified:** a 6-digit code is sent to the address (printed in the backend terminal until you set `SMTP_*`; turn off with `EMAIL_VERIFICATION=false`), and disposable-mail domains are refused. Separate, non-overlapping portals:

| Customer portal                                               | Translator / advocate portal                                                                                        |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Overview (documents, spend, avg. accuracy)                    | Earnings & job history (monthly chart, ledger)                                                                      |
| New translation (PDF / Word / TXT up to **2 GB**)             | Certification jobs (open board, my jobs; a **type dropdown** appears for accounts that can take more than one kind) |
| My translations (live progress, accuracy score, download)     | Cases with digital seal · Lead network · Drafting — **Advocate Translators only**                                   |
| Certifications (track advocate work, download certified file) | Verification (KYC)                                                                                                  |
| Payments (history & invoices)                                 |                                                                                                                     |

**Flow:** upload → whole document translated in the same format/layout → **pay (dummy checkout)** → download → a **pop-up** offers _Certified_, _Court Certified_ or _Advocate Translator_ (priced per page) → the request lands on the advocate job board → a verified advocate accepts, uploads the certified file and earns **70%** → the customer downloads it.

### The three professional types

| Type                       | Takes these jobs                                       | Also gets                             | KYC credential                                                          |
| -------------------------- | ------------------------------------------------------ | ------------------------------------- | ----------------------------------------------------------------------- |
| Certified Translator       | Certified                                              | –                                     | Certifying body + certificate/membership number + certificate           |
| Court Certified Translator | Court Certified                                        | –                                     | Court/authority of empanelment + empanelment number + letter            |
| Advocate Translator        | Certified, Court Certified **and** Advocate Translator | Cases & seals, lead network, drafting | State Bar Council + enrolment number (e.g. `D/1234/2015`) + certificate |

All three also submit PAN or Aadhaar and an ID proof. These rules are easy to change: job eligibility in `backend/app/pricing.py` (`PROVIDER_TYPES`), credentials in `backend/app/services/kyc.py` (`CREDENTIALS`). Accounts created before this change are treated as Advocate Translators.

### Chunking (LangChain text splitter)

Content is split with `RecursiveCharacterTextSplitter` from the `langchain-text-splitters` package (`backend/app/services/chunking.py`), which cuts at the most natural boundary that fits — paragraph, line, sentence, clause, word:

- **Translation:** any passage over 2,000 characters is split into chunks (no overlap, so nothing is duplicated), translated, and re-joined with the original spacing and paragraph breaks. A guard falls back to a plain word-boundary split if the text could not be rebuilt exactly. Formatting-tagged passages are never cut.
- **Chatbot:** `company.md` sections are split into 700-character chunks with 100 characters of overlap, so answers come from the precise passage.

### Dummy payments

No money moves. Card or UPI checkout is simulated and every outcome is testable: card `4242 4242 4242 4242` succeeds, `4000 0000 0000 0002` is declined, `4000 0000 0000 9995` has insufficient funds; UPI `fail@upi` is declined. Only the last 4 digits are stored. Set `PAYMENT_REQUIRED=false` to skip payment while testing. Prices live in `backend/app/pricing.py`.

### Accuracy indicator (truthful by design)

No machine translation can be proven 100% accurate, so the score is an **estimate built from checks that actually run**: completeness, numbers/dates preserved, correct script, formatting kept (+ the AI's own self-assessment at a low weight). It is capped at 97, always labelled an estimate, and clicking it shows the evidence. Logic: `backend/app/services/quality.py`.

### Professional verification (KYC)

Every translator/advocate submits: legal name, mobile, city, **PAN or Aadhaar** (format and Aadhaar checksum validated), an ID proof, and the credential for their type (see the table above). Duplicate registration numbers/IDs are blocked, and the whole portal stays locked until verified.

> ⚠️ **Be clear about what this proves.** Automated checks validate _format and consistency_; they cannot confirm a person is really a practising advocate. With `KYC_AUTO_APPROVE=true` (default, for the prototype) valid details are approved instantly. **For real use set `KYC_AUTO_APPROVE=false` and `ADMIN_KEY=<secret>`**, then open **http://localhost:8000/admin** (type it in the address bar — there is deliberately no Admin button on the public site), sign in with the key, and review each submission — view the uploaded documents, then **Approve** or **Reject** (a reason is required; the applicant sees it and is e-mailed). **Revoke** removes an approved professional's access and returns their in-progress jobs to the job board. Admin sessions last 2 hours; 5 wrong keys lock sign-in for 15 minutes; every decision is stored in the `admin_audit` collection. The API is also at `/docs` under _admin_ (`POST /api/admin/login`, or the legacy `X-Admin-Key` header). Best practice: check the number with the State Bar Council or a KYC provider first, ideally after checking the number with the State Bar Council or a KYC provider.

### Chatbot with company knowledge

The assistant answers **only from `backend/knowledge/company.md`** (retrieved by keyword scoring, no extra API calls). **Edit that file with your real company information** (it currently holds sensible defaults and a placeholder support email), then restart. Prices are filled in automatically from `pricing.py`. If a question isn't covered it says so instead of guessing, and if the AI key is missing or the quota is used up it still answers straight from the knowledge base.

### Edge cases

See [`docs/EDGE_CASES.md`](docs/EDGE_CASES.md): every error state handled (and where), plus a reusable prompt template for building new features with an AI assistant so error states are designed in.

## Configuration (`.env`)

See `.env.example`. Key options: `GEMINI_API_KEY` (+ `GEMINI_API_KEY_2` backup, `GEMINI_MODEL`), `PAYMENT_REQUIRED`, `KYC_AUTO_APPROVE`, `ADMIN_KEY`, `EMAIL_VERIFICATION`, `SMTP_*`, `MONGODB_URI`. Put them in `.env` here or in `backend/.env`; restart after editing. Check http://127.0.0.1:8000/api/health → `"gemini_configured": true`.

## Notes & limits

- **Free Gemini keys have tight limits** (about 5 requests/minute and a daily cap). The app sends few large requests and waits when Google asks, so documents can take a minute or two. If you hit the limit: add `GEMINI_API_KEY_2`, set `GEMINI_MODEL=gemini-2.5-flash-lite`, or enable billing.
- **2 GB uploads** are accepted and streamed to disk, but translating enormous files takes a long time and many AI requests; behind a reverse proxy (nginx etc.) also raise its body-size limit (`client_max_body_size 2g;`).
- Translation keeps the format: Word is edited in place (styles, tables, headers/footers, footnotes), PDF text blocks are redrawn on the original pages, TXT keeps its paragraphs. Not supported: scanned/image-only PDFs, image files, old `.doc`, password-protected PDFs.
- PDF output uses [PyMuPDF](https://pymupdf.readthedocs.io) (AGPL — fine for internal use; check the licence before selling).
- Drafting still produces a template draft rather than calling an AI model.
- AI translations are not legal advice.

## Tests

`cd backend && pip install pytest mongomock && pytest tests` (62 tests) · `cd frontend && npm test` (10 UI tests).

```
backend/app/  routers/ (auth, customer, payments, advocate, kyc, admin, chat)  services/ (gemini, translate, chunking, quality, document/docx/pdf_translate, kyc, payments_gateway, knowledge, chatbot, files)
backend/knowledge/company.md   ← chatbot's company information (edit me)
frontend/src/ components/ (Landing, AuthPage, PortalShell, Checkout, CertPopup, AccuracyBadge, Chatbot, customer/*, advocate/*)
```

## Preview, dynamic pricing, urgency and logs

- **Preview only.** The website never receives the full translated text: `GET /api/customer/requests/{id}/text` returns only the first third of the translation (a fixed excerpt, cut at a whole word). The complete translation is only the file download, after payment. The preview also blocks copy / drag / print in the browser, but the real limit is on the server.
- **Dynamic AI price and token use.** Each document is analysed offline (word and sentence length, legal terms, numbers/clause references, script, tables) as _simple_, _standard_ or _complex_. AI price per page = ₹49 × 0.8 / 1.0 / 1.4. Simple text also gets a much shorter prompt and no extra "thinking" tokens; complex text gets a thinking budget. The customer sees why the price is what it is. Certified / Court-Certified / Advocate prices stay fixed per page.
- **Delivery speed.** Normal ×1, Urgent ×1.5, Express ×2 on every service, chosen in a dropdown. Promised delivery: Certified 3 days / 24 h / 12 h, Court-Certified 4 days / 36 h / 12 h, Advocate 5 days / 48 h / 24 h. Urgent and Express AI jobs use their own processing lane; professional jobs show a due time and the most urgent appear first on the job board. All prices are calculated on the server (`pricing.py`).
- **Logs.** Admin → _Logs_ shows API requests, errors, translations (tokens, complexity, time), payments and system health, with filters, search and auto-refresh. Passwords, tokens, card details and document text are never logged; addresses are masked; entries expire after `LOG_RETENTION_DAYS`.

---

## Meeting requirements: what was added

| #   | Requirement                                  | Status                                                                                                                                                                                           |
| --- | -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | One-third preview before payment             | Server returns only the first third of the translation (`/text`); the full text is only in the paid file download.                                                                               |
| 2   | Redis cache + Gemini Flash                   | Gemini 2.5 Flash is the model. Repeated segments are served from an **encrypted** Redis cache (set `REDIS_URL`; off when empty). Simple documents use a lean prompt and a small thinking budget. |
| 3   | Token tracking by language and document type | Admin → Logs → _Token usage_: tokens, tokens/page and cache-hit rate per language and per document type (feeds dynamic pricing).                                                                 |
| 4   | Three urgency options per service            | Normal / Urgent / Express (×1 / ×1.5 / ×2) with a delivery time, for AI and every professional category. Prices are always calculated on the server.                                             |
| 5   | Compress PDFs over 500 MB                    | `PDF_COMPRESS_MB` (default 500). Images are recompressed before translation; your original is never changed.                                                                                     |
| 6   | HTTPS/TLS + security logs                    | See below.                                                                                                                                                                                       |
| 7   | Country-specific ID verification             | See below.                                                                                                                                                                                       |

### HTTPS / TLS

- **Production:** `DOMAIN=example.com docker compose -f docker-compose.yml -f docker-compose.https.yml up -d` — Caddy gets and renews a free certificate, the app port is closed, and the app runs with `TRUST_PROXY=true FORCE_HTTPS=true` (http → https redirect, HSTS).
- **Direct TLS:** set `SSL_CERTFILE` / `SSL_KEYFILE` (`./scripts/make-dev-cert.sh` makes a self-signed one for testing) and run `./start.sh`.
- Every response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`; pages carry a Content-Security-Policy (`SECURITY_CSP=false` turns that off). `/api/health` is never redirected.

### Security activity log (Admin → Logs → Security)

Failed / blocked / successful sign-ins, wrong-portal attempts, refused requests (401/403/429), admin sign-ins, KYC decisions and KYC document views. E-mail addresses and passwords are never stored — accounts and addresses appear only as short keyed tags. After `LOGIN_MAX_FAILURES` (5) wrong passwords for one account within `LOGIN_WINDOW_MINUTES` (15), sign-in is paused with a 429 (this also blocks the real owner for that time — the usual trade-off).

### Country-specific ID verification

Professionals pick their country; the form then asks for that country's ID documents, validates the number's format (and checksum where one exists: Aadhaar, Emirates ID, Singapore NRIC), accepts that country's phone format (stored as +country-code number) and bar bodies. Built in: India (PAN, Aadhaar, passport), US, UK, Canada, Australia, UAE, Singapore, Germany, and _Other country_ (passport + international number). Add a country by adding one entry to `backend/app/services/countries.py`. Names with accents or non-Latin letters are accepted. India behaves exactly as before, and older records read as India. These are format checks only — the uploaded document and review are the real verification.

### Redis cache: how to check it is working

- `docker compose up` already starts Redis and sets `REDIS_URL`. Without Docker: run `redis-server`, then put `REDIS_URL=redis://localhost:6379/0` in `.env`.
- Admin → Logs → _System_ shows the cache state (connected / unavailable / off), hits, misses and stored entries; translation logs show `cached_segments`. Translate the same document twice — the second run uses 0 tokens.
- Stored values are encrypted and keys are hashes, so Redis never holds readable legal text. If Redis goes down, translation continues without the cache.
- Tests: the cache tests use an in-memory fake Redis; two extra tests run against a real server when one is reachable (`redis-server --port 6390`, or `REDIS_TEST_URL`).
- `docker-compose.https.yml` needs Docker Compose v2.24 or newer.

---

## Login, languages, navigation and international verification

**Password show/hide** — every password field (sign in, sign up, reset, change password) has an eye button; new-password fields show a strength guide.

**Forgot password** — `Sign in → Forgot password?` → enter the e-mail → a single-use link (default 30 minutes, `RESET_TOKEN_MINUTES`) is e-mailed → _Reset password_ page → sign in again.

- The answer never reveals whether an e-mail has an account; only a keyed hash of the token is stored; a newer link replaces older ones.
- Resetting signs out every existing session and lifts a sign-in lockout. Expired, used and invalid links each get their own message and a "request a new link" button.
- **Set `PUBLIC_URL`** (for example `https://glt.example.com`) in production — without it, and with SMTP configured, reset is refused rather than trusting the Host header. With no SMTP (local testing) the link is printed in the backend terminal.
- Limits: 3 reset e-mails per account and 10 requests per network address per hour (`RESET_MAX_PER_HOUR`, `RESET_MAX_PER_IP_HOUR`). Events appear under Admin → Logs → Security (no e-mail addresses, no tokens).

**Language dropdown** — searchable; sections _Recently used_ (that customer's own last languages) → _Most used by customers_ (ranked from real `translation_requests` data, refreshed every 5 minutes) → _All languages (A–Z)_. Until there are 20 requests the built-in Popular list is used. No language was removed. API: `GET /api/languages/suggestions` (names only, no counts).

**Home navigation** — every portal page (customer, certified, court-certified, advocate translator) shows `Home / <page>` at the top plus a _Home_ item first in the menu; the logo goes to the public website. A new **Profile** page (all roles) has the profile-completion checklist, name, country (professionals) and change password.

**International KYC** — country is chosen at professional sign-up (pre-fills verification) and can be changed in Profile or on the verification form. India keeps PAN / Aadhaar (+ passport); 25 countries plus "Other country" are built in, each with _Other official ID_; add more in `backend/app/services/countries.py`. The country and document type are stored on the existing KYC record; older records read as India.

**Database changes (all backward compatible, no migration needed):** new collection `password_resets` (auto-expiring); optional fields on `users`: `country`, `password_changed_at`, `lockout_cleared_at`; `country` on `kyc` records. Existing documents are untouched.

## Admin console (accounts, roles, audit)

Open **/admin** (typed in the address bar — there is no public Admin button).

**First time:** with `ADMIN_KEY` set in `.env`, the page offers _Create super admin_. Enter the key once, plus your name, email and a password. That creates **the one super admin**. Sign in, then add an authenticator app (Google/Microsoft Authenticator, Authy, 1Password…) when asked.
**After that** the key no longer signs in (set `ADMIN_KEY_LOGIN=true` to keep it as a break-glass option). `ADMIN_REQUIRE_2FA=false` turns the authenticator requirement off (not recommended).

| Role                          | Can do                                                                                                                                                   |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Admin** (any number)        | Overview, KYC verification, Users (suspend / restore), Translations, Payments, Jobs (put back on the board / assign), Logs, own password & authenticator |
| **Super admin** (exactly one) | Everything an admin can, plus **Admins** (create, deactivate, reset access) and **Admin activity** — every action of every admin, with names and times   |

- The super admin creates admins; a temporary password is shown **once** and must be changed (and an authenticator added) at first sign-in. _Reset access_ ends all sessions, removes the authenticator and issues a new temporary password. Deactivating an admin signs them out immediately.
- Admins see **metadata only** (file names, status, amounts) — never translated text. KYC documents open through an audited viewer.
- Suspended customers/professionals are signed out at once and can't sign in; their data is kept. Suspensions, reassignments, KYC decisions, document views and admin changes are all written to `admin_audit` with the admin's name and the reason.
- Security: passwords hashed (bcrypt); authenticator secrets encrypted at rest; a TOTP code can't be reused; failed sign-ins are throttled per account and per address; sessions last 2 hours and end on password change.
- API: `POST /api/admin/setup`, `/auth/login`, `GET /me`, `/overview`, `/users`, `/requests`, `/payments`, `/jobs`, `/audit`, … (see `/docs`).

## Sign-in menu

The site's _Sign in_ menu has two choices — **Customer** and **Translator**. Choosing _Translator_ opens the three types (Certified, Court Certified, Advocate Translator).

## Allocation, tokens and logs (workflow update)

**Lifecycle of a certification request:** paid → unique reference (`ref`) → _pending_ in its category queue → _assigned_ (offered to one translator) → _accepted_ → _in progress_ (first download of the document) → _completed_ (certified file uploaded, customer notified). Every step is stored in the job's `history` and shown in Admin → Jobs → Timeline.

**Allocation** (`services/allocation.py`): oldest request first (FIFO) within its category; the offer goes to the available, verified, non-suspended translator with the fewest active jobs (ties: the one assigned longest ago). Nobody gets more than `ALLOC_MAX_ACTIVE` active jobs. A declined offer, an offer unanswered after `ALLOC_RESPONSE_MINUTES`, a translator going unavailable, or a suspension puts the job back in the queue and offers it to the next person (never the same one twice). Transitions are atomic, so two simultaneous requests or claims can't give a job to two people. Admins can reassign manually (Jobs page); the reason is kept in the audit trail.

| Setting                  | Default | Meaning                                       |
| ------------------------ | ------- | --------------------------------------------- |
| `ALLOC_AUTO`             | `true`  | `false` keeps the old self-service board only |
| `ALLOC_MAX_ACTIVE`       | `3`     | workload limit per translator                 |
| `ALLOC_RESPONSE_MINUTES` | `30`    | time to answer an offer                       |
| `ALLOC_SWEEP_SECONDS`    | `60`    | how often expired offers are re-queued        |

**Notifications:** in-app (bell icon, 90-day retention) for translators and customers; e-mail too if SMTP is configured.

**Tokens:** each translation stores input/output/total tokens, document name, size, pages, language pair, type and processing time. Usage marked _estimated_ was not reported by the AI service. Admin → Tokens shows totals, per customer and per translator (the AI tokens spent on documents they certified).

**Logs:** registration, sign-ins, uploads, translation requests/completions/failures, payments, allocation events and admin actions, with user, request ID, status and details. Filters: date, user, activity, status, request ID, free text; paged; detail view with the related timeline. Security and admin-action entries are super-admin only. Persistence needs a real MongoDB.
