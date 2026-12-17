"""Core data models, JSON serialization, and PyInstaller-safe path helpers."""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional


APP_DIR_NAME = "FrameworkContractReviewer"


def get_resource_path(rel_path: str) -> Path:
    """Resolve a bundled resource path in both dev and PyInstaller frozen modes."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(getattr(sys, "_MEIPASS"))
    else:
        base_dir = Path(__file__).resolve().parent.parent
    return base_dir / rel_path


def get_user_data_dir() -> Path:
    """Return writable user data directory for rules, settings, and review history.

    Priority:
    1. `FCR_DATA_DIR` environment variable (useful for tests or custom portable setups).
    2. Portable mode: if running frozen and `portable.flag` or `user_data` exists next to the exe.
    3. `%LOCALAPPDATA%\\FrameworkContractReviewer` on Windows (or `~/.local/share/FrameworkContractReviewer`).
    """
    env_dir = os.environ.get("FCR_DATA_DIR", "").strip()
    if env_dir:
        data_dir = Path(env_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.flag").exists() or (exe_dir / "user_data").exists():
            data_dir = exe_dir / "user_data"
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir

    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        data_dir = Path(local_app_data) / APP_DIR_NAME
    else:
        data_dir = Path.home() / ".local" / "share" / APP_DIR_NAME

    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


class RiskLevel(str, Enum):
    """Risk severity levels for legal review findings and diff changes."""

    HIGH = "高风险"
    MEDIUM = "中风险"
    LOW = "低风险"
    INFO = "提示"

    @classmethod
    def from_value(cls, value: Any) -> "RiskLevel":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            text = value.strip()
            for member in cls:
                if text == member.value or text.upper() == member.name:
                    return member
        raise ValueError(f"Unsupported RiskLevel value: {value!r}")

    @property
    def severity_rank(self) -> int:
        return {
            RiskLevel.HIGH: 3,
            RiskLevel.MEDIUM: 2,
            RiskLevel.LOW: 1,
            RiskLevel.INFO: 0,
        }[self]


def _parse_optional_risk_level(value: Any) -> Optional[RiskLevel]:
    if value is None or value == "":
        return None
    return RiskLevel.from_value(value)


@dataclass
class ContractParagraph:
    index: int
    text: str
    section: str = ""
    page: int = 0
    is_heading: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "text": self.text,
            "section": self.section,
            "page": self.page,
            "is_heading": self.is_heading,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ContractParagraph":
        return cls(
            index=int(data.get("index", 0)),
            text=str(data.get("text", "")),
            section=str(data.get("section", "")),
            page=int(data.get("page", 0)),
            is_heading=bool(data.get("is_heading", False)),
        )


@dataclass
class ContractDocument:
    file_path: str
    file_name: str
    file_type: str
    paragraphs: list[ContractParagraph]
    full_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.full_text and self.paragraphs:
            self.full_text = "\n".join(p.text for p in self.paragraphs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "file_name": self.file_name,
            "file_type": self.file_type,
            "paragraphs": [p.to_dict() for p in self.paragraphs],
            "full_text": self.full_text,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ContractDocument":
        paragraphs = [
            ContractParagraph.from_dict(p) if isinstance(p, dict) else p
            for p in data.get("paragraphs", [])
        ]
        return cls(
            file_path=str(data.get("file_path", "")),
            file_name=str(data.get("file_name", "")),
            file_type=str(data.get("file_type", "")),
            paragraphs=paragraphs,
            full_text=str(data.get("full_text", "")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass
class ReviewRule:
    id: str
    name: str
    category: str
    risk_level: RiskLevel
    rule_type: str
    patterns: list[str]
    exclude_patterns: list[str] = field(default_factory=list)
    description: str = ""
    legal_basis: str = ""
    suggestion: str = ""
    sample_clause: str = ""
    enabled: bool = True
    escalate_to_legal: bool = False

    def __post_init__(self) -> None:
        self.risk_level = RiskLevel.from_value(self.risk_level)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "risk_level": self.risk_level.value,
            "rule_type": self.rule_type,
            "patterns": list(self.patterns),
            "exclude_patterns": list(self.exclude_patterns),
            "description": self.description,
            "legal_basis": self.legal_basis,
            "suggestion": self.suggestion,
            "sample_clause": self.sample_clause,
            "enabled": self.enabled,
            "escalate_to_legal": self.escalate_to_legal,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReviewRule":
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            category=str(data.get("category", "通用")),
            risk_level=RiskLevel.from_value(data.get("risk_level", RiskLevel.MEDIUM)),
            rule_type=str(data.get("rule_type", "regex_match")),
            patterns=[str(p) for p in data.get("patterns", [])],
            exclude_patterns=[str(p) for p in data.get("exclude_patterns", [])],
            description=str(data.get("description", "")),
            legal_basis=str(data.get("legal_basis", "")),
            suggestion=str(data.get("suggestion", "")),
            sample_clause=str(data.get("sample_clause", "")),
            enabled=bool(data.get("enabled", True)),
            escalate_to_legal=bool(data.get("escalate_to_legal", False)),
        )


@dataclass
class ReviewFinding:
    id: str
    rule_id: str
    rule_name: str
    category: str
    risk_level: RiskLevel
    paragraph_index: int
    section: str
    matched_text: str
    context_text: str
    issue_summary: str
    legal_basis: str
    suggestion: str
    sample_clause: str
    escalate_to_legal: bool = False
    status: str = "待处理"
    reviewer_note: str = ""
    source: str = "rule"

    def __post_init__(self) -> None:
        self.risk_level = RiskLevel.from_value(self.risk_level)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "category": self.category,
            "risk_level": self.risk_level.value,
            "paragraph_index": self.paragraph_index,
            "section": self.section,
            "matched_text": self.matched_text,
            "context_text": self.context_text,
            "issue_summary": self.issue_summary,
            "legal_basis": self.legal_basis,
            "suggestion": self.suggestion,
            "sample_clause": self.sample_clause,
            "escalate_to_legal": self.escalate_to_legal,
            "status": self.status,
            "reviewer_note": self.reviewer_note,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReviewFinding":
        return cls(
            id=str(data.get("id", uuid.uuid4().hex[:12])),
            rule_id=str(data.get("rule_id", "")),
            rule_name=str(data.get("rule_name", "")),
            category=str(data.get("category", "")),
            risk_level=RiskLevel.from_value(data.get("risk_level", RiskLevel.MEDIUM)),
            paragraph_index=int(data.get("paragraph_index", -1)),
            section=str(data.get("section", "")),
            matched_text=str(data.get("matched_text", "")),
            context_text=str(data.get("context_text", "")),
            issue_summary=str(data.get("issue_summary", "")),
            legal_basis=str(data.get("legal_basis", "")),
            suggestion=str(data.get("suggestion", "")),
            sample_clause=str(data.get("sample_clause", "")),
            escalate_to_legal=bool(data.get("escalate_to_legal", False)),
            status=str(data.get("status", "待处理")),
            reviewer_note=str(data.get("reviewer_note", "")),
            source=str(data.get("source", "rule")),
        )


@dataclass
class ChecklistItem:
    id: str
    category: str
    title: str
    guidance: str
    redline: bool = False
    checked: bool = False
    result: str = "未核查"
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "title": self.title,
            "guidance": self.guidance,
            "redline": self.redline,
            "checked": self.checked,
            "result": self.result,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChecklistItem":
        return cls(
            id=str(data["id"]),
            category=str(data.get("category", "")),
            title=str(data.get("title", "")),
            guidance=str(data.get("guidance", "")),
            redline=bool(data.get("redline", False)),
            checked=bool(data.get("checked", False)),
            result=str(data.get("result", "未核查")),
            note=str(data.get("note", "")),
        )


@dataclass
class DiffChange:
    change_type: str
    template_index: int
    vendor_index: int
    template_text: str
    vendor_text: str
    risk_level: Optional[RiskLevel] = None
    risk_reason: str = ""

    def __post_init__(self) -> None:
        self.risk_level = _parse_optional_risk_level(self.risk_level)

    def to_dict(self) -> dict[str, Any]:
        return {
            "change_type": self.change_type,
            "template_index": self.template_index,
            "vendor_index": self.vendor_index,
            "template_text": self.template_text,
            "vendor_text": self.vendor_text,
            "risk_level": self.risk_level.value if self.risk_level else None,
            "risk_reason": self.risk_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DiffChange":
        return cls(
            change_type=str(data.get("change_type", "equal")),
            template_index=int(data.get("template_index", -1)),
            vendor_index=int(data.get("vendor_index", -1)),
            template_text=str(data.get("template_text", "")),
            vendor_text=str(data.get("vendor_text", "")),
            risk_level=_parse_optional_risk_level(data.get("risk_level")),
            risk_reason=str(data.get("risk_reason", "")),
        )


@dataclass
class ReviewReport:
    id: str
    created_at: str
    contract_name: str
    contract_path: str
    reviewer_name: str = ""
    supplier_name: str = ""
    contract_category: str = "集采框架协议"
    findings: list[ReviewFinding] = field(default_factory=list)
    checklist: list[ChecklistItem] = field(default_factory=list)
    diff_changes: list[DiffChange] = field(default_factory=list)
    overall_recommendation: str = ""
    needs_legal_escalation: bool = False
    escalation_reasons: list[str] = field(default_factory=list)
    summary_notes: str = ""

    @classmethod
    def new_id(cls) -> str:
        return f"RPT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    @classmethod
    def now_iso(cls) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def risk_counts(self) -> dict[str, int]:
        counts = {
            RiskLevel.HIGH.value: 0,
            RiskLevel.MEDIUM.value: 0,
            RiskLevel.LOW.value: 0,
            RiskLevel.INFO.value: 0,
        }
        for finding in self.findings:
            counts[finding.risk_level.value] = counts.get(finding.risk_level.value, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "created_at": self.created_at,
            "contract_name": self.contract_name,
            "contract_path": self.contract_path,
            "reviewer_name": self.reviewer_name,
            "supplier_name": self.supplier_name,
            "contract_category": self.contract_category,
            "findings": [f.to_dict() for f in self.findings],
            "checklist": [c.to_dict() for c in self.checklist],
            "diff_changes": [d.to_dict() for d in self.diff_changes],
            "overall_recommendation": self.overall_recommendation,
            "needs_legal_escalation": self.needs_legal_escalation,
            "escalation_reasons": list(self.escalation_reasons),
            "summary_notes": self.summary_notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReviewReport":
        return cls(
            id=str(data.get("id") or cls.new_id()),
            created_at=str(data.get("created_at") or cls.now_iso()),
            contract_name=str(data.get("contract_name", "")),
            contract_path=str(data.get("contract_path", "")),
            reviewer_name=str(data.get("reviewer_name", "")),
            supplier_name=str(data.get("supplier_name", "")),
            contract_category=str(data.get("contract_category", "集采框架协议")),
            findings=[
                ReviewFinding.from_dict(f) if isinstance(f, dict) else f
                for f in data.get("findings", [])
            ],
            checklist=[
                ChecklistItem.from_dict(c) if isinstance(c, dict) else c
                for c in data.get("checklist", [])
            ],
            diff_changes=[
                DiffChange.from_dict(d) if isinstance(d, dict) else d
                for d in data.get("diff_changes", [])
            ],
            overall_recommendation=str(data.get("overall_recommendation", "")),
            needs_legal_escalation=bool(data.get("needs_legal_escalation", False)),
            escalation_reasons=[str(r) for r in data.get("escalation_reasons", [])],
            summary_notes=str(data.get("summary_notes", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, raw: str) -> "ReviewReport":
        return cls.from_dict(json.loads(raw))
