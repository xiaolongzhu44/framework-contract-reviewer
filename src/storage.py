"""Local SQLite and JSON persistence for review history, settings, and custom rules."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from src.models import ReviewReport, ReviewRule, RiskLevel, get_user_data_dir


DEFAULT_SETTINGS: dict[str, Any] = {
    "reviewer_name": "",
    "company_name": "",
    "department": "集中采购部",
    "default_category": "集采框架协议",
    "llm_enabled": False,
    "llm_base_url": "",
    "llm_api_key": "",
    "llm_model": "gpt-4o-mini",
    "auto_save_history": True,
    "last_template_path": "",
}


def _resolve_data_dir(data_dir: Optional[Path] = None) -> Path:
    base = Path(data_dir) if data_dir is not None else get_user_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _get_db_path(data_dir: Optional[Path] = None) -> Path:
    return _resolve_data_dir(data_dir) / "review_history.db"


def _connect_db(data_dir: Optional[Path] = None) -> sqlite3.Connection:
    db_path = _get_db_path(data_dir)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS review_reports (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            contract_name TEXT NOT NULL,
            contract_path TEXT NOT NULL,
            reviewer_name TEXT NOT NULL DEFAULT '',
            supplier_name TEXT NOT NULL DEFAULT '',
            contract_category TEXT NOT NULL DEFAULT '集采框架协议',
            overall_recommendation TEXT NOT NULL DEFAULT '',
            needs_legal_escalation INTEGER NOT NULL DEFAULT 0,
            high_count INTEGER NOT NULL DEFAULT 0,
            medium_count INTEGER NOT NULL DEFAULT 0,
            low_count INTEGER NOT NULL DEFAULT 0,
            info_count INTEGER NOT NULL DEFAULT 0,
            total_findings INTEGER NOT NULL DEFAULT 0,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_review_reports_created_at ON review_reports(created_at DESC)"
    )
    conn.commit()
    return conn


def save_report(report: ReviewReport, data_dir: Optional[Path] = None) -> str:
    """Insert or update a ReviewReport in SQLite history storage."""
    if not report.id:
        report.id = ReviewReport.new_id()
    if not report.created_at:
        report.created_at = ReviewReport.now_iso()

    counts = report.risk_counts()
    payload = report.to_json(indent=None)

    conn = _connect_db(data_dir)
    try:
        conn.execute(
            """
            INSERT INTO review_reports (
                id, created_at, contract_name, contract_path,
                reviewer_name, supplier_name, contract_category,
                overall_recommendation, needs_legal_escalation,
                high_count, medium_count, low_count, info_count,
                total_findings, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                created_at = excluded.created_at,
                contract_name = excluded.contract_name,
                contract_path = excluded.contract_path,
                reviewer_name = excluded.reviewer_name,
                supplier_name = excluded.supplier_name,
                contract_category = excluded.contract_category,
                overall_recommendation = excluded.overall_recommendation,
                needs_legal_escalation = excluded.needs_legal_escalation,
                high_count = excluded.high_count,
                medium_count = excluded.medium_count,
                low_count = excluded.low_count,
                info_count = excluded.info_count,
                total_findings = excluded.total_findings,
                payload_json = excluded.payload_json
            """,
            (
                report.id,
                report.created_at,
                report.contract_name,
                report.contract_path,
                report.reviewer_name,
                report.supplier_name,
                report.contract_category,
                report.overall_recommendation,
                1 if report.needs_legal_escalation else 0,
                counts.get(RiskLevel.HIGH.value, 0),
                counts.get(RiskLevel.MEDIUM.value, 0),
                counts.get(RiskLevel.LOW.value, 0),
                counts.get(RiskLevel.INFO.value, 0),
                len(report.findings),
                payload,
            ),
        )
        conn.commit()
        return report.id
    finally:
        conn.close()


def list_reports(
    limit: int = 100,
    search: str = "",
    data_dir: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Return summary records of saved review reports, newest first."""
    conn = _connect_db(data_dir)
    try:
        if search.strip():
            like = f"%{search.strip()}%"
            cursor = conn.execute(
                """
                SELECT
                    id, created_at, contract_name, contract_path,
                    reviewer_name, supplier_name, contract_category,
                    overall_recommendation, needs_legal_escalation,
                    high_count, medium_count, low_count, info_count, total_findings
                FROM review_reports
                WHERE contract_name LIKE ? OR supplier_name LIKE ? OR reviewer_name LIKE ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (like, like, like, limit),
            )
        else:
            cursor = conn.execute(
                """
                SELECT
                    id, created_at, contract_name, contract_path,
                    reviewer_name, supplier_name, contract_category,
                    overall_recommendation, needs_legal_escalation,
                    high_count, medium_count, low_count, info_count, total_findings
                FROM review_reports
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            )
        rows = cursor.fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["needs_legal_escalation"] = bool(item["needs_legal_escalation"])
            results.append(item)
        return results
    finally:
        conn.close()


def load_report(report_id: str, data_dir: Optional[Path] = None) -> Optional[ReviewReport]:
    """Load a full ReviewReport by its ID, or None if not found."""
    conn = _connect_db(data_dir)
    try:
        row = conn.execute(
            "SELECT payload_json FROM review_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
        if row is None:
            return None
        return ReviewReport.from_json(row["payload_json"])
    finally:
        conn.close()


def delete_report(report_id: str, data_dir: Optional[Path] = None) -> bool:
    """Delete a saved ReviewReport by ID. Returns True if a row was deleted."""
    conn = _connect_db(data_dir)
    try:
        cursor = conn.execute("DELETE FROM review_reports WHERE id = ?", (report_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def _settings_path(data_dir: Optional[Path] = None) -> Path:
    return _resolve_data_dir(data_dir) / "settings.json"


def load_settings(data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Load persisted user settings merged with defaults."""
    settings = dict(DEFAULT_SETTINGS)
    path = _settings_path(data_dir)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                settings.update(raw)
        except (OSError, json.JSONDecodeError):
            pass
    return settings


def save_settings(settings: dict[str, Any], data_dir: Optional[Path] = None) -> dict[str, Any]:
    """Persist user settings merged with defaults and return the saved dict."""
    merged = dict(DEFAULT_SETTINGS)
    merged.update(settings)
    path = _settings_path(data_dir)
    path.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return merged


def _custom_rules_path(data_dir: Optional[Path] = None) -> Path:
    return _resolve_data_dir(data_dir) / "custom_rules.json"


def load_custom_rules(data_dir: Optional[Path] = None) -> list[ReviewRule]:
    """Load user-added or overridden ReviewRule objects from JSON."""
    path = _custom_rules_path(data_dir)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        rules: list[ReviewRule] = []
        for item in raw:
            if isinstance(item, dict):
                rules.append(ReviewRule.from_dict(item))
        return rules
    except (OSError, json.JSONDecodeError, KeyError, ValueError):
        return []


def save_custom_rules(rules: list[ReviewRule], data_dir: Optional[Path] = None) -> None:
    """Persist custom or overridden ReviewRule objects to JSON."""
    path = _custom_rules_path(data_dir)
    payload = [r.to_dict() for r in rules]
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
