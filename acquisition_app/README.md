# Opportunity Acquisition Desk

A local-first, standalone MVP for managing the user's Tanzania + global opportunity pipeline. It is a companion to the scheduled ChatGPT scout/client/QA agents and Gmail drafts; it does not send email or submit applications.

## Run locally

From the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn acquisition_app.main:app --host 127.0.0.1 --port 8010 --reload
```

Open http://127.0.0.1:8010.

The app uses Python's built-in SQLite database. By default it stores data in `acquisition_app/data/acquisition.sqlite3`. Set `ACQUISITION_DB_PATH` or `ACQUISITION_DATA_DIR` to move the database. The data directory is local and should be backed up.

## Workflow and controls

- Discovery → Verification → Qualification → Draft → User approval → User action → Outcome → Learning.
- A record cannot become QUALIFIED until the source is marked VERIFIED and OPEN.
- On-site/hybrid/in-person opportunities in Tanzania are restricted to Dar es Salaam.
- International remote opportunities cannot be qualified unless Tanzania eligibility is explicitly YES.
- A saved Gmail draft is not an application. APPROVED_FOR_USER_ACTION is not a sent application.
- The app contains no send-email, form-submission, outreach, payment, or credential-handling feature.
- Duplicate source/title/employer combinations are updated rather than inserted as a second record.
- Evidence confidence is recorded separately; the attractiveness score is a heuristic, not a success probability.

## Scoring

Each dimension is 0–10. The score is a weighted 0–100 prioritization aid:

- Candidate fit: 25%
- Evidence confidence: 20%
- Financial value: 20%
- Win likelihood assessment: 15%
- Time-to-income: 10%
- Effort efficiency: 5%
- Risk control (10 = low/controlled risk): 5%

Do not treat the score as a probability or guarantee.

## API

- `GET /api/health`
- `GET /api/opportunities?status=&category=`
- `POST /api/opportunities` with JSON matching the intake fields.

The app binds to 127.0.0.1 in the recommended run command. Do not expose it to a public network without adding authentication, CSRF protection, rate limits, and a security review.
