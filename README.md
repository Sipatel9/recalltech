# RecallTech — Smart Electronics Inventory

[![Tests](https://github.com/Sipatel9/recalltech/actions/workflows/tests.yml/badge.svg)](https://github.com/Sipatel9/recalltech/actions/workflows/tests.yml)

RecallTech is a full-stack inventory, sales and invoicing app for a small electronics resale business. I built it for a family member who buys and sells phones, tablets and laptops to shopkeepers and individual customers, and who kept everything in a paper notebook.

It replaces the notebook with one place to record stock, find any device in seconds, record sales, issue invoices, and ask questions about the business in plain English — including by voice through Siri.

**Live app:** [recalltech.onrender.com](https://recalltech.onrender.com) (login required — it holds real business records)

---

## The problem

| In the notebook | In RecallTech |
|---|---|
| Forgetting where a phone is stored | Every device has a shelf / box location and a movement history |
| Not knowing what's still in stock | Live stock status: in stock, reserved, sold |
| Forgetting who bought what, and for how much | Customer and sales history for every device |
| Working out profit by hand | Automatic revenue, gross profit and stock value |
| Typing long IMEI and serial numbers | Barcode, camera and hardware-scanner input with checksum validation |
| Writing invoices by hand | Numbered PDF invoices generated from the sale record |
| Searching pages for an answer | An assistant that answers questions from the records |

## Features

**Inventory**
- Add devices by scanning the box label (camera or hardware barcode scanner) or typing details
- Reads several barcodes from one photo and classifies them (IMEI with Luhn check, serial, GTIN)
- Warns straight away if an IMEI or serial number is already recorded
- "Add another like this" for bulk stock entry
- Search by model, IMEI, serial, colour or location; identical phones are told apart by serial number

**Sales and invoices**
- Single or bulk sales, with buyer, shop and sales channel
- Numbered PDF invoices that list each device's IMEI / serial number
- Correct mistakes safely: edit a sale before invoicing, cancel a sale (devices return to stock, the invoice is voided), edit or delete devices — every change is kept in the device history

**Business insight**
- Dashboard with revenue, gross profit, stock value and sales by channel
- Business advisor: daily summary, dead-stock alerts, what to sell first, prices below cost, missing details

**Assistant (no paid AI required)**
- Answers questions such as *"Where is my Samsung S24?"*, *"Who bought the iPhone 14?"*, *"How much profit did I make last month?"*, *"What did I sell last?"*, *"Give me its invoice"*
- Understands spelling mistakes, run-together words and follow-ups ("who bought **it**?", "and the S24?")
- Every answer comes from the database — numbers are never guessed
- Siri endpoint so the owner can ask questions by voice while driving

**Demo and Real modes**
- A separate Demo mode with test records, so new features can be tried without touching real business data

## Security

- Sign-up with owner approval, Argon2 password hashing
- Two-factor authentication (TOTP, e.g. Google Authenticator)
- Signed, server-side sessions stored in PostgreSQL; rate limiting on login and voice endpoints
- Real and Demo records are kept strictly apart in every query
- Secrets live only in environment variables — never in the repository

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, ZXing (barcodes), Tesseract.js (label text) |
| Backend | Python, FastAPI, psycopg 3, ReportLab (PDF invoices), slowapi |
| Database | PostgreSQL (Neon) |
| Deployment | Docker on Render (single container serving API + built frontend) |

## Architecture

```
iPhone / browser ──► React app (Vite build) ──┐
                                               ├──► FastAPI ──► PostgreSQL (Neon)
Siri Shortcut ──► /siri/voice (API key) ───────┘        │
                                                         └──► PDF invoices (ReportLab)
```

The assistant is a rule-based language layer in Python (`backend/assistant_brain.py`): it normalises the question (spelling repair against the business's own device and customer vocabulary), works out the subject (device, customer, sale, period) and the intent, keeps conversation context for follow-ups, and answers with SQL-backed figures.

## Testing

Every change is checked automatically by **GitHub Actions** ([see the runs](https://github.com/Sipatel9/recalltech/actions/workflows/tests.yml)):

- **50 backend tests** (`backend/tests/`, pytest) run against a real **PostgreSQL 16** database with the same tables and rules as production, rebuilt with fictional data before every test
- A full **production build** of the React frontend

What the tests cover:

| Area | Examples of what is checked |
|---|---|
| Sales & invoices | A bulk sale of one of two identical phones plus a tablet sells only the chosen devices; the invoice lists every item, its serial number and the correct total; an invoice can't be issued twice or without a billing address |
| Fixing mistakes | Edits are saved and written to the device history; duplicate IMEI/serial numbers (even with spaces) are blocked; a sold device can't be deleted; cancelling a sale returns stock and voids the invoice |
| Assistant | 15 everyday questions including typos ("wher is samsng galaxy s 24"); follow-ups ("how much did I pay for **it**"); "what did I sell last"; an invoice is only issued after the user says "yes"; Siri can never issue one |
| Data separation | Real Business and Demo records never mix in answers, edits or the advisor |
| Business advisor | Today's figures, dead stock, prices below cost, reserved stock |

The tests refuse to run unless the database name contains `test`, so they can never touch real business data.

```bash
cd backend
pip install -r requirements-cloud.txt -r requirements-dev.txt
PGHOST=localhost PGUSER=postgres PGPASSWORD=postgres PGDATABASE=recalltech_test pytest -v
```

## Running locally

Requirements: Python 3.12+, Node.js 20+, PostgreSQL.

```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-cloud.txt
# create backend/.env with PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD
uvicorn main:app --reload

# Frontend (second terminal)
cd frontend
npm install
npm run dev
```

## Roadmap

- Feedback-driven improvements from day-to-day use in the business
- Siri voice shortcuts on the owner's iPhone
- Optional cloud backups and multi-staff roles

---

Built by **Samira Patel** — Computer Science graduate, University of Central Lancashire.
