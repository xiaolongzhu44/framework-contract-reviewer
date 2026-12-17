"""Document parsing, template diffing, report export, and optional AI review client."""

from src.io_handlers.diff_engine import (
    compare_contracts,
    render_inline_diff_html,
    summarize_diff,
)
from src.io_handlers.doc_parser import parse_contract
from src.io_handlers.llm_client import (
    LLMClientError,
    ai_review_clause,
    ai_review_contract_summary,
    test_connection,
)
from src.io_handlers.report_exporter import (
    export_annotated_docx,
    export_findings_excel,
    export_review_report_docx,
)

__all__ = [
    "parse_contract",
    "compare_contracts",
    "render_inline_diff_html",
    "summarize_diff",
    "export_annotated_docx",
    "export_review_report_docx",
    "export_findings_excel",
    "LLMClientError",
    "test_connection",
    "ai_review_clause",
    "ai_review_contract_summary",
]
