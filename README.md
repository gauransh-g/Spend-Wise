# SpendWise

[![CI](https://github.com/gauransh-g/Spend-Wise/actions/workflows/ci.yml/badge.svg)](https://github.com/gauransh-g/Spend-Wise/actions/workflows/ci.yml)

Track spending, scan receipts, split group costs, and see where your balance is heading.

Built with FastAPI, React, TypeScript, scikit-learn, Tesseract and PostgreSQL.

![SpendWise dashboard](docs/screenshots/spendwise_dashboard.png)

## What it does

- **Receipt scanning.** Upload a photo or PDF. Tesseract reads it, and a parser built around Indian invoices (HSN codes, CGST/SGST, rounding lines) extracts the merchant, date, tax, total and items. You check the draft before it's saved, and doubtful readings are flagged.
- **30-day cash-flow forecast.** Shows the expected balance with a likely range, and the days your bills fall due.
- **Group splitting.** Equal or custom shares, and settling up in at most *n − 1* payments for *n* people. Friends can be added by name and link their own account later with an invite link.
- **Copilot.** Ask "how much did I spend on food last month?" or say "spent 450 on Swiggy yesterday". It looks up your real figures, and never saves anything without your confirmation.
- **Budgets, recurring payments and unusual spending**, worked out from your history.
- **Bank statement import** from CSV, with duplicate detection, and export.

The demo gives every visitor a private account with five months of sample data, deleted after 24 hours.

## How it works

```mermaid
graph LR
    UI["React + TypeScript"] -->|"/api/v1, JWT"| API["FastAPI"]
    API --> OCR["Receipts<br/>Tesseract + parser"]
    API --> ML["Forecast, categories,<br/>recurring, anomalies"]
    API --> Split["Group balances"]
    API --> Copilot["Copilot"]
    Copilot -->|"function calling (optional)"| Gemini["Gemini API"]
    Copilot --> Tools["Read-only, per-user tools"]
    OCR & ML & Split & Tools --> DB[("PostgreSQL / SQLite")]
```

In production a single container serves both the API and the built frontend.

**Forecast.** Recurring bills and income are detected by interval and amount, then placed on their expected dates. The rest is predicted per day with ridge regression on weekday, trend and time of month. The model is backtested on the latest 14 days and only used if it beats a plain daily average. On the demo data its daily error is about ₹350, against about ₹640 for the average; that data is synthetic, so expect different numbers on yours. The app shows the comparison for your own history.

**Copilot.** With a Gemini key, the model answers through function calling on tools limited to the signed-in user. Without a key, or if Gemini fails, a rule-based engine answers using the same tools. With Gemini on, questions and the figures needed to answer them are sent to Google.

**Categories.** Your own past choice for a merchant comes first, then keyword rules, then a TF-IDF and logistic regression classifier, which falls back to "Other" when unsure.

**Money.** Amounts are stored as `DECIMAL`, and splits are calculated in paise, so shares always add up to the total.

## Run it locally

You need Python 3.12+, Node 22+, and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) on your PATH for scanning images.

```bash
git clone https://github.com/gauransh-g/Spend-Wise.git
cd Spend-Wise/backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload   # http://localhost:8000/docs
```

In a second terminal:

```bash
cd Spend-Wise/frontend
npm install
npm run dev                     # http://localhost:5173
```

It uses SQLite with no setup. To change settings, copy `backend/.env.example` to `backend/.env`.

## Deploy for free (Render and Neon)

1. Create a project at [neon.com](https://neon.com) and copy its connection string.
2. In [Render](https://dashboard.render.com), choose **New → Blueprint** and select this repository. It reads `render.yaml`.
3. Paste the connection string as `DATABASE_URL`. Add a `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey), or leave it blank.

Tables are created on first start. Render's free services sleep after 15 idle minutes, so the next visit takes about a minute to load.

Anywhere else that runs containers works too:

```bash
docker build -t spendwise .
docker run -p 8000:8000 -e SECRET_KEY=<32+ random characters> -e DATABASE_URL=postgresql://... spendwise
```

## Tests

```bash
cd backend && pytest && ruff check .
cd frontend && npm run lint && npm run build
```

CI runs the backend tests on both SQLite and PostgreSQL, then builds the Docker image and checks that it starts.

After changing a model: `alembic revision --autogenerate -m "what changed"`. Migrations run when the app starts.

## Known limits

- OCR depends on photo quality. Crumpled or handwritten receipts often need correcting.
- Rate limits are kept in memory, so they only hold for a single instance.
- Changing currency changes the symbol; it doesn't convert amounts.
- There is no password reset by email yet.

## License

[MIT](LICENSE)
