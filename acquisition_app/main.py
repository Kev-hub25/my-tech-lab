from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("ACQUISITION_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = Path(os.getenv("ACQUISITION_DB_PATH", str(DATA_DIR / "acquisition.sqlite3")))
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="Opportunity Acquisition Desk",
    version="0.1.0",
    description="Local-first opportunity pipeline with evidence, scoring and human approval gates.",
)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

STATUSES = (
    "DISCOVERED",
    "VERIFYING",
    "QUALIFIED",
    "DRAFTED",
    "AWAITING_USER_APPROVAL",
    "APPROVED_FOR_USER_ACTION",
    "SUBMITTED",
    "INTERVIEW",
    "OFFER",
    "WON",
    "LOST",
    "REJECTED",
    "EXPIRED",
    "MISSED",
)

TRANSITIONS = {
    "DISCOVERED": {"VERIFYING", "REJECTED", "EXPIRED"},
    "VERIFYING": {"QUALIFIED", "REJECTED", "EXPIRED"},
    "QUALIFIED": {"DRAFTED", "AWAITING_USER_APPROVAL", "REJECTED", "EXPIRED"},
    "DRAFTED": {"AWAITING_USER_APPROVAL", "REJECTED", "EXPIRED"},
    "AWAITING_USER_APPROVAL": {"APPROVED_FOR_USER_ACTION", "DRAFTED", "REJECTED"},
    "APPROVED_FOR_USER_ACTION": {"SUBMITTED", "DRAFTED", "REJECTED"},
    "SUBMITTED": {"INTERVIEW", "OFFER", "WON", "LOST", "EXPIRED", "MISSED"},
    "INTERVIEW": {"OFFER", "WON", "LOST", "MISSED"},
    "OFFER": {"WON", "LOST"},
    "WON": set(),
    "LOST": set(),
    "REJECTED": set(),
    "EXPIRED": set(),
    "MISSED": set(),
}

SCORE_WEIGHTS = {
    "candidate_fit": 25,
    "evidence_confidence": 20,
    "financial_value": 20,
    "win_likelihood": 15,
    "time_to_income": 10,
    "effort_efficiency": 5,
    "risk_control": 5,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def make_key(category: str, title: str, organization: str, source_url: str) -> str:
    raw = "|".join(normalized(v) for v in (category, title, organization, source_url))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def calculate_score(values: dict[str, Any]) -> float:
    weighted = sum(
        max(0, min(10, int(values.get(field, 0) or 0))) * weight
        for field, weight in SCORE_WEIGHTS.items()
    )
    return round(weighted / 10, 1)


@contextmanager
def db() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with db() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opportunity_key TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                organization TEXT NOT NULL,
                country TEXT NOT NULL DEFAULT 'Tanzania',
                location TEXT NOT NULL DEFAULT '',
                work_mode TEXT NOT NULL DEFAULT 'Unknown',
                tanzania_eligible TEXT NOT NULL DEFAULT 'UNKNOWN',
                source_name TEXT NOT NULL DEFAULT '',
                source_url TEXT NOT NULL DEFAULT '',
                found_at TEXT NOT NULL,
                deadline TEXT NOT NULL DEFAULT '',
                compensation TEXT NOT NULL DEFAULT '',
                hours TEXT NOT NULL DEFAULT '',
                open_status TEXT NOT NULL DEFAULT 'UNKNOWN',
                verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
                evidence_confidence INTEGER NOT NULL DEFAULT 0,
                candidate_fit INTEGER NOT NULL DEFAULT 0,
                financial_value INTEGER NOT NULL DEFAULT 0,
                win_likelihood INTEGER NOT NULL DEFAULT 0,
                time_to_income INTEGER NOT NULL DEFAULT 0,
                effort_efficiency INTEGER NOT NULL DEFAULT 0,
                risk_control INTEGER NOT NULL DEFAULT 0,
                attractiveness_score REAL NOT NULL DEFAULT 0,
                requirements_gap TEXT NOT NULL DEFAULT '',
                kill_criteria TEXT NOT NULL DEFAULT '',
                next_action TEXT NOT NULL DEFAULT '',
                draft_url TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'DISCOVERED',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_opportunities_status ON opportunities(status)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_opportunities_category ON opportunities(category)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS opportunity_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opportunity_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                from_status TEXT NOT NULL DEFAULT '',
                to_status TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT '',
                occurred_at TEXT NOT NULL,
                FOREIGN KEY(opportunity_id) REFERENCES opportunities(id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_opportunity ON opportunity_events(opportunity_id, occurred_at)"
        )


@app.on_event("startup")
def startup() -> None:
    init_db()


def opportunity_payload(
    category: str,
    title: str,
    organization: str,
    country: str = "Tanzania",
    location: str = "",
    work_mode: str = "Unknown",
    tanzania_eligible: str = "UNKNOWN",
    source_name: str = "",
    source_url: str = "",
    deadline: str = "",
    compensation: str = "",
    hours: str = "",
    open_status: str = "UNKNOWN",
    verification_status: str = "UNVERIFIED",
    evidence_confidence: int = 0,
    candidate_fit: int = 0,
    financial_value: int = 0,
    win_likelihood: int = 0,
    time_to_income: int = 0,
    effort_efficiency: int = 0,
    risk_control: int = 0,
    requirements_gap: str = "",
    kill_criteria: str = "",
    next_action: str = "",
    draft_url: str = "",
    notes: str = "",
) -> dict[str, Any]:
    scores = {
        "evidence_confidence": evidence_confidence,
        "candidate_fit": candidate_fit,
        "financial_value": financial_value,
        "win_likelihood": win_likelihood,
        "time_to_income": time_to_income,
        "effort_efficiency": effort_efficiency,
        "risk_control": risk_control,
    }
    for key, value in scores.items():
        if not 0 <= int(value) <= 10:
            raise HTTPException(status_code=422, detail=f"{key} must be between 0 and 10")

    if not title.strip() or not organization.strip():
        raise HTTPException(status_code=422, detail="Title and organization/client are required")

    key = make_key(category, title, organization, source_url)
    now = utc_now()
    return {
        "opportunity_key": key,
        "category": category.strip(),
        "title": title.strip(),
        "organization": organization.strip(),
        "country": country.strip() or "Tanzania",
        "location": location.strip(),
        "work_mode": work_mode.strip(),
        "tanzania_eligible": tanzania_eligible.strip().upper(),
        "source_name": source_name.strip(),
        "source_url": source_url.strip(),
        "found_at": now,
        "deadline": deadline.strip(),
        "compensation": compensation.strip(),
        "hours": hours.strip(),
        "open_status": open_status.strip().upper(),
        "verification_status": verification_status.strip().upper(),
        **scores,
        "attractiveness_score": calculate_score(scores),
        "requirements_gap": requirements_gap.strip(),
        "kill_criteria": kill_criteria.strip(),
        "next_action": next_action.strip(),
        "draft_url": draft_url.strip(),
        "status": "DISCOVERED",
        "notes": notes.strip(),
        "created_at": now,
        "updated_at": now,
    }


class OpportunityIn(BaseModel):
    category: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=2, max_length=240)
    organization: str = Field(min_length=2, max_length=240)
    country: str = "Tanzania"
    location: str = ""
    work_mode: str = "Unknown"
    tanzania_eligible: str = "UNKNOWN"
    source_name: str = ""
    source_url: str = ""
    deadline: str = ""
    compensation: str = ""
    hours: str = ""
    open_status: str = "UNKNOWN"
    verification_status: str = "UNVERIFIED"
    evidence_confidence: int = Field(default=0, ge=0, le=10)
    candidate_fit: int = Field(default=0, ge=0, le=10)
    financial_value: int = Field(default=0, ge=0, le=10)
    win_likelihood: int = Field(default=0, ge=0, le=10)
    time_to_income: int = Field(default=0, ge=0, le=10)
    effort_efficiency: int = Field(default=0, ge=0, le=10)
    risk_control: int = Field(default=0, ge=0, le=10)
    requirements_gap: str = ""
    kill_criteria: str = ""
    next_action: str = ""
    draft_url: str = ""
    notes: str = ""


def save_opportunity(payload: dict[str, Any]) -> tuple[int, bool]:
    columns = list(payload.keys())
    placeholders = ", ".join("?" for _ in columns)
    values = [payload[column] for column in columns]
    with db() as connection:
        existing = connection.execute(
            "SELECT id FROM opportunities WHERE opportunity_key = ?",
            (payload["opportunity_key"],),
        ).fetchone()
        if existing:
            connection.execute(
                """
                UPDATE opportunities
                SET source_name = ?, source_url = ?, deadline = ?, open_status = ?,
                    verification_status = ?, evidence_confidence = ?, candidate_fit = ?,
                    financial_value = ?, win_likelihood = ?, time_to_income = ?,
                    effort_efficiency = ?, risk_control = ?, attractiveness_score = ?,
                    requirements_gap = ?, kill_criteria = ?, next_action = ?, draft_url = ?,
                    notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload["source_name"], payload["source_url"], payload["deadline"],
                    payload["open_status"], payload["verification_status"],
                    payload["evidence_confidence"], payload["candidate_fit"],
                    payload["financial_value"], payload["win_likelihood"],
                    payload["time_to_income"], payload["effort_efficiency"],
                    payload["risk_control"], payload["attractiveness_score"],
                    payload["requirements_gap"], payload["kill_criteria"],
                    payload["next_action"], payload["draft_url"], payload["notes"],
                    utc_now(), existing["id"],
                ),
            )
            connection.execute(
                """
                INSERT INTO opportunity_events
                (opportunity_id, event_type, detail, occurred_at)
                VALUES (?, 'RECORD_REFRESHED', 'Duplicate identity matched; evidence and scoring fields refreshed.', ?)
                """,
                (existing["id"], utc_now()),
            )
            return int(existing["id"]), False

        connection.execute(
            f"INSERT INTO opportunities ({', '.join(columns)}) VALUES ({placeholders})",
            values,
        )
        row = connection.execute(
            "SELECT id FROM opportunities WHERE opportunity_key = ?",
            (payload["opportunity_key"],),
        ).fetchone()
        connection.execute(
            """
            INSERT INTO opportunity_events
            (opportunity_id, event_type, to_status, detail, occurred_at)
            VALUES (?, 'CREATED', 'DISCOVERED', 'Opportunity entered the pipeline.', ?)
            """,
            (row["id"], utc_now()),
        )
        return int(row["id"]), True


def get_opportunity(opportunity_id: int) -> sqlite3.Row | None:
    with db() as connection:
        return connection.execute(
            "SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)
        ).fetchone()


def check_qualification(row: sqlite3.Row) -> None:
    if row["open_status"] != "OPEN":
        raise HTTPException(status_code=409, detail="Only verified OPEN opportunities can be qualified")
    if row["verification_status"] != "VERIFIED":
        raise HTTPException(status_code=409, detail="Verification must be VERIFIED before qualification")
    if not row["source_url"].strip():
        raise HTTPException(status_code=409, detail="A direct evidence/source URL is required before qualification")
    country = normalized(row["country"])
    mode = normalized(row["work_mode"])
    location = normalized(row["location"])
    if country == "tanzania" and mode in {"on site", "hybrid", "in person"}:
        if "dar es salaam" not in location:
            raise HTTPException(
                status_code=409,
                detail="Local on-site/hybrid opportunities are restricted to Dar es Salaam",
            )
    if country != "tanzania":
        if mode != "remote":
            raise HTTPException(
                status_code=409,
                detail="International opportunities must be fully remote for this candidate",
            )
        if row["tanzania_eligible"] != "YES":
            raise HTTPException(
                status_code=409,
                detail="International remote eligibility for Tanzania must be explicitly YES",
            )


def update_status(opportunity_id: int, new_status: str) -> None:
    new_status = new_status.strip().upper()
    if new_status not in STATUSES:
        raise HTTPException(status_code=422, detail="Unknown pipeline status")
    row = get_opportunity(opportunity_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    current = row["status"]
    if new_status == current:
        return
    if new_status not in TRANSITIONS[current]:
        raise HTTPException(status_code=409, detail=f"Invalid transition: {current} → {new_status}")
    if new_status == "QUALIFIED":
        check_qualification(row)
    with db() as connection:
        connection.execute(
            "UPDATE opportunities SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, utc_now(), opportunity_id),
        )
        connection.execute(
            """
            INSERT INTO opportunity_events
            (opportunity_id, event_type, from_status, to_status, detail, occurred_at)
            VALUES (?, 'STATUS_CHANGED', ?, ?, 'Status changed through the local dashboard/API.', ?)
            """,
            (opportunity_id, current, new_status, utc_now()),
        )


def fetch_opportunities(status: str = "", category: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if category:
        clauses.append("category = ?")
        params.append(category)
    sql = "SELECT * FROM opportunities"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY attractiveness_score DESC, updated_at DESC"
    with db() as connection:
        return [dict(row) for row in connection.execute(sql, params).fetchall()]


def dashboard_stats() -> dict[str, int]:
    with db() as connection:
        total = connection.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
        review = connection.execute(
            "SELECT COUNT(*) FROM opportunities WHERE status IN ('AWAITING_USER_APPROVAL','APPROVED_FOR_USER_ACTION')"
        ).fetchone()[0]
        active = connection.execute(
            "SELECT COUNT(*) FROM opportunities WHERE status NOT IN ('WON','LOST','REJECTED','EXPIRED','MISSED')"
        ).fetchone()[0]
        won = connection.execute(
            "SELECT COUNT(*) FROM opportunities WHERE status = 'WON'"
        ).fetchone()[0]
    return {"total": total, "active": active, "review": review, "won": won}


@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    status: str = "",
    category: str = "",
) -> HTMLResponse:
    opportunities = fetch_opportunities(status, category)
    categories = sorted({item["category"] for item in fetch_opportunities()})
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "opportunities": opportunities,
            "stats": dashboard_stats(),
            "statuses": STATUSES,
            "selected_status": status,
            "selected_category": category,
            "categories": categories,
        },
    )


@app.post("/opportunities")
def create_from_form(
    category: str = Form(...),
    title: str = Form(...),
    organization: str = Form(...),
    country: str = Form("Tanzania"),
    location: str = Form(""),
    work_mode: str = Form("Unknown"),
    tanzania_eligible: str = Form("UNKNOWN"),
    source_name: str = Form(""),
    source_url: str = Form(""),
    deadline: str = Form(""),
    compensation: str = Form(""),
    hours: str = Form(""),
    open_status: str = Form("UNKNOWN"),
    verification_status: str = Form("UNVERIFIED"),
    evidence_confidence: int = Form(0),
    candidate_fit: int = Form(0),
    financial_value: int = Form(0),
    win_likelihood: int = Form(0),
    time_to_income: int = Form(0),
    effort_efficiency: int = Form(0),
    risk_control: int = Form(0),
    requirements_gap: str = Form(""),
    kill_criteria: str = Form(""),
    next_action: str = Form(""),
    draft_url: str = Form(""),
    notes: str = Form(""),
) -> RedirectResponse:
    payload = opportunity_payload(
        category, title, organization, country, location, work_mode,
        tanzania_eligible, source_name, source_url, deadline, compensation,
        hours, open_status, verification_status, evidence_confidence,
        candidate_fit, financial_value, win_likelihood, time_to_income,
        effort_efficiency, risk_control, requirements_gap, kill_criteria,
        next_action, draft_url, notes,
    )
    save_opportunity(payload)
    return RedirectResponse("/", status_code=303)


@app.post("/opportunities/{opportunity_id}/status")
def change_status(
    opportunity_id: int,
    status: str = Form(...),
) -> RedirectResponse:
    update_status(opportunity_id, status)
    return RedirectResponse("/", status_code=303)


@app.get("/api/opportunities")
def api_list(status: str = "", category: str = "") -> JSONResponse:
    return JSONResponse(fetch_opportunities(status, category))


@app.post("/api/opportunities")
def api_create(payload: OpportunityIn) -> JSONResponse:
    data = opportunity_payload(**payload.model_dump())
    opportunity_id, created = save_opportunity(data)
    return JSONResponse(
        {"id": opportunity_id, "created": created, "status": "DISCOVERED"},
        status_code=201 if created else 200,
    )


@app.get("/api/opportunities/{opportunity_id}/events")
def api_events(opportunity_id: int) -> JSONResponse:
    if get_opportunity(opportunity_id) is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    with db() as connection:
        rows = connection.execute(
            """
            SELECT event_type, from_status, to_status, detail, occurred_at
            FROM opportunity_events
            WHERE opportunity_id = ?
            ORDER BY occurred_at ASC, id ASC
            """,
            (opportunity_id,),
        ).fetchall()
    return JSONResponse([dict(row) for row in rows])


@app.get("/api/health")
def health() -> dict[str, str]:
    with db() as connection:
        connection.execute("SELECT 1").fetchone()
    return {"status": "ok", "database": "connected", "mode": "local-first"}
