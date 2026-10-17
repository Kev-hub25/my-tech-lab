# MY TECH LAB - Financial Evidence Extraction Engine V6
"""
Candidate financial metric extraction with provenance.
Values remain unverified; mappings require source-heading review.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

ENGINE_VERSION = "FINANCIAL_EVIDENCE_ENGINE_V6_20261015"
DEFAULT_CURRENCY = "TZS"
DEFAULT_SCALE = "MILLIONS"

TOKEN_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:\(\s*[-−]?\d[\d,]*(?:\.\d+)?%?\s*\)"
    r"|[-−]?\d[\d,]*(?:\.\d+)?%?|[—–-])(?![A-Za-z0-9])"
)

FOUR_COLUMN_PROFILE = [
    {"entity": "GROUP", "period": "CURRENT_QUARTER", "period_end": "2025-12-31"},
    {"entity": "GROUP", "period": "PREVIOUS_QUARTER", "period_end": "2025-09-30"},
    {"entity": "BANK", "period": "CURRENT_QUARTER", "period_end": "2025-12-31"},
    {"entity": "BANK", "period": "PREVIOUS_QUARTER", "period_end": "2025-09-30"},
]
EIGHT_COLUMN_PROFILE = [
    {"entity": "GROUP", "period": "CURRENT_QUARTER", "period_end": "2025-12-31"},
    {"entity": "GROUP", "period": "COMPARATIVE_QUARTER", "period_end": "2024-12-31"},
    {"entity": "BANK", "period": "CURRENT_QUARTER", "period_end": "2025-12-31"},
    {"entity": "BANK", "period": "COMPARATIVE_QUARTER", "period_end": "2024-12-31"},
    {"entity": "GROUP", "period": "CURRENT_YEAR", "period_end": "2025-12-31"},
    {"entity": "GROUP", "period": "PREVIOUS_YEAR", "period_end": "2024-12-31"},
    {"entity": "BANK", "period": "CURRENT_YEAR", "period_end": "2025-12-31"},
    {"entity": "BANK", "period": "PREVIOUS_YEAR", "period_end": "2024-12-31"},
]

METRIC_DEFINITIONS = [
    ("total_assets", "Total assets", [r"total\s+assets"], "currency", 4, "FOUR_COLUMN_POSITIONAL"),
    ("customer_deposits", "Customer deposits", [r"customer\s+deposits"], "currency", 4, "FOUR_COLUMN_POSITIONAL"),
    ("loans_net", "Loans, advances and overdrafts", [r"loans?,?\s+advances?\s+and\s+overdrafts"], "currency", 4, "FOUR_COLUMN_POSITIONAL"),
    ("total_liabilities", "Total liabilities", [r"total\s+liabilities"], "currency", 4, "FOUR_COLUMN_POSITIONAL"),
    ("net_income_after_tax", "Net income after tax", [r"net\s+income\s*\(?\s*loss\s*\)?\s*after\s+income\s+tax", r"net\s+income\s+after\s+tax"], "currency", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("interest_income", "Interest income", [r"(?<!net )interest\s+income"], "currency", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("net_interest_income", "Net interest income", [r"net\s+interest\s+income"], "currency", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("loan_impairment_losses", "Impairment losses on loans and advances", [r"impairment\s+losses\s+on\s+loans?\s+and\s+advances?"], "currency", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("earnings_per_share", "Basic earnings per share", [r"basic\s+earnings\s+per\s+share"], "currency_per_share", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("npl_ratio", "Non-performing loans to gross loans", [r"non[- ]performing\s+loans?\s+to\s+(?:total\s+)?gross\s+loans?"], "percentage", 4, None),
    ("return_on_assets", "Return on average total assets", [r"return\s+on\s+average\s+total\s+assets"], "percentage", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("return_on_equity", "Return on average shareholders' funds", [r"return\s+on\s+average\s+shareholders[’']?\s+funds"], "percentage", 8, "EIGHT_COLUMN_POSITIONAL"),
    ("deposit_growth", "Deposits growth", [r"deposits?\s+growth"], "percentage", 4, None),
    ("assets_growth", "Assets growth", [r"assets?\s+growth"], "percentage", 4, None),
]

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def stable_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def parse_number(token: str) -> float | None:
    token = token.strip().replace(",", "").replace("−", "-")
    if not token or token in {"-", "—", "–"}:
        return None
    negative = token.startswith("(") and token.endswith(")")
    token = token.strip("()").strip().removesuffix("%").strip()
    try:
        number = float(token)
    except ValueError:
        return None
    return -abs(number) if negative else number

def extract_numeric_tokens(text: str, source_offset: int = 0) -> list[dict[str, Any]]:
    output = []
    for match in TOKEN_PATTERN.finditer(text):
        raw = match.group(0).strip()
        value = parse_number(raw)
        output.append({
            "raw": raw, "value": value, "is_percentage": "%" in raw,
            "is_placeholder": value is None,
            "source_span": {"start": source_offset + match.start(), "end": source_offset + match.end()},
        })
    return output

def locate_metric_row(text: str, aliases: list[str]) -> tuple[str | None, str | None, dict[str, int] | None]:
    matches = []
    for alias in aliases:
        matches.extend((m.start(), m.end(), m.group(0)) for m in re.finditer(alias, text, re.I))
    if not matches:
        return None, None, None
    start, label_end, label = matches[0]
    # Bound the excerpt at the next line break, so unrelated rows are not absorbed.
    line_end = text.find("\n", label_end)
    if line_end < 0:
        line_end = len(text)
    excerpt = text[start:line_end].strip()
    actual_start = start + len(text[start:line_end]) - len(text[start:line_end].lstrip())
    return excerpt, label, {"start": actual_start, "end": actual_start + len(excerpt)}

def detect_reporting_context(text: str) -> dict[str, Any]:
    lowered = text.lower()
    period = "2025-12-31" if any(x in lowered for x in ("31/12/2025", "31st december 2025", "31 december 2025")) else None
    if any(x in lowered for x in ("amounts in million shillings", "amounts in million tshs", "amounts in millions of shillings")):
        currency, scale = DEFAULT_CURRENCY, DEFAULT_SCALE
    elif any(x in lowered for x in ("amounts in thousand shillings", "amounts in thousand tshs")):
        currency, scale = DEFAULT_CURRENCY, "THOUSANDS"
    else:
        currency, scale = None, None
    return {"period_end_hint": period, "currency_hint": currency, "scale_hint": scale, "status": "INFERRED_FROM_SOURCE_TEXT"}

def infer_value_positions(metric: str, values: list[dict[str, Any]], unit: str, layout_profile: str | None = None) -> list[dict[str, Any]]:
    # Dates/entities are deliberately left unknown for performance indicators until their headings are confirmed.
    profile = FOUR_COLUMN_PROFILE if layout_profile == "FOUR_COLUMN_POSITIONAL" else EIGHT_COLUMN_PROFILE if layout_profile == "EIGHT_COLUMN_POSITIONAL" else None
    compatible = profile is not None and len(profile) == len(values)
    result = []
    for i, item in enumerate(values):
        column = profile[i] if compatible else {}
        result.append({
            "value": item["value"], "raw_value": item["raw"], "unit": unit,
            "entity": column.get("entity", "UNKNOWN"), "period": column.get("period", "UNKNOWN"),
            "period_end": column.get("period_end"), "position_index": i,
            "source_span": item["source_span"], "is_placeholder": item["is_placeholder"],
            "mapping_profile": layout_profile,
            "mapping_status": "PROFILE_BASED_REQUIRES_REVIEW" if compatible else "UNKNOWN_COLUMN_MAPPING",
        })
    return result

def extract_financial_metrics(inspection: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(inspection, dict):
        raise TypeError("inspection must be a dictionary.")
    text = inspection.get("text") or ""
    inspection_id = inspection.get("id")
    finding_id = inspection.get("finding_id")
    source_url = inspection.get("final_url") or inspection.get("source_url") or inspection.get("requested_url")
    source_hash = inspection.get("content_sha256") or stable_key(text)
    base = {
        "engine_version": ENGINE_VERSION, "created_at": utc_now(),
        "inspection_id": inspection_id, "finding_id": finding_id,
        "source_url": source_url, "source_content_sha256": source_hash,
    }
    if not text.strip():
        return {**base, "status": "NO_SOURCE_TEXT", "metric_count": 0, "metrics": [],
                "warnings": ["The source inspection contains no extractable text."]}
    context, metrics, warnings = detect_reporting_context(text), [], []
    for metric, label, aliases, unit_type, expected_count, profile in METRIC_DEFINITIONS:
        row, matched_label, span = locate_metric_row(text, aliases)
        if not row or span is None:
            warnings.append(f"Metric not located: {metric}")
            continue
        label_match = re.search("|".join(f"(?:{a})" for a in aliases), row, re.I)
        if not label_match:
            warnings.append(f"Could not isolate label for {metric}.")
            continue
        tokens = extract_numeric_tokens(row[label_match.end():], span["start"] + label_match.end())
        if unit_type == "percentage":
            tokens = [t for t in tokens if t["is_percentage"]]
        count_ok = len(tokens) == expected_count
        if not count_ok:
            warnings.append(f"{metric}: expected {expected_count} value(s), found {len(tokens)}. Values retained for review.")
        unit = unit_type
        if unit_type == "currency":
            unit = f"{context['currency_hint'] or 'UNKNOWN_CURRENCY'}_{context['scale_hint'] or 'UNKNOWN_SCALE'}"
        elif unit_type == "currency_per_share":
            unit = "UNKNOWN_CURRENCY_PER_SHARE"
        positioned = infer_value_positions(metric, tokens, unit, profile)
        key = "|".join((str(inspection_id or ""), metric, str(matched_label or ""), str(source_url or "")))
        metrics.append({
            "metric_id": stable_key(key), "metric": metric, "display_name": label,
            "matched_source_label": matched_label, "values": positioned,
            "source_row_excerpt": row[:500], "source_span": span, "source_url": source_url,
            "inspection_id": inspection_id, "finding_id": finding_id,
            "source_content_sha256": source_hash, "reporting_context": context,
            "extraction_status": "EXTRACTED_UNVERIFIED" if count_ok and positioned and all(v["mapping_status"] == "PROFILE_BASED_REQUIRES_REVIEW" for v in positioned) else "EXTRACTED_LAYOUT_REVIEW_REQUIRED",
            "verification_status": "UNVERIFIED", "review_required": True,
            "value_count_matches_expected": count_ok, "expected_value_counts": [expected_count],
            "actual_value_count": len(tokens), "mapping_profile": profile,
            "mapping_status": positioned[0]["mapping_status"] if positioned else "NO_VALUES_EXTRACTED",
            "engine_version": ENGINE_VERSION, "extracted_at": utc_now(),
        })
    return {
        **base, "status": "EXTRACTION_COMPLETED_REVIEW_REQUIRED" if metrics else "NO_METRICS_EXTRACTED",
        "reporting_context": context, "metric_count": len(metrics), "metrics": metrics,
        "warnings": warnings,
        "note": "Candidate evidence only. Confirm source row, headings, entity, period, units, signs and positions before use.",
    }
