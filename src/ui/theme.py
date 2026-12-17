"""Enterprise light theme palette, semantic risk colors, and global QSS stylesheet."""

from __future__ import annotations

from src.models import RiskLevel

# Core Enterprise Palette
SIDEBAR_BG = "#1E293B"
SIDEBAR_HOVER = "#334155"
SIDEBAR_ACTIVE = "#0F172A"
SIDEBAR_ACCENT = "#38BDF8"
SIDEBAR_TEXT = "#E2E8F0"
SIDEBAR_MUTED = "#94A3B8"

APP_BG = "#F8FAFC"
CARD_BG = "#FFFFFF"
BORDER_COLOR = "#E2E8F0"
BORDER_STRONG = "#CBD5E1"
TEXT_PRIMARY = "#0F172A"
TEXT_SECONDARY = "#475569"
TEXT_MUTED = "#64748B"

PRIMARY_BLUE = "#2563EB"
PRIMARY_BLUE_HOVER = "#1D4ED8"
PRIMARY_BLUE_LIGHT = "#EFF6FF"

# Semantic Risk Colors
RISK_HIGH_FG = "#DC2626"
RISK_HIGH_BG = "#FEF2F2"
RISK_HIGH_BORDER = "#FECACA"

RISK_MEDIUM_FG = "#D97706"
RISK_MEDIUM_BG = "#FFFBEB"
RISK_MEDIUM_BORDER = "#FDE68A"

RISK_LOW_FG = "#2563EB"
RISK_LOW_BG = "#EFF6FF"
RISK_LOW_BORDER = "#BFDBFE"

RISK_INFO_FG = "#475569"
RISK_INFO_BG = "#F1F5F9"
RISK_INFO_BORDER = "#CBD5E1"

SUCCESS_FG = "#059669"
SUCCESS_BG = "#ECFDF5"
SUCCESS_BORDER = "#A7F3D0"

FONT_FAMILY = "Microsoft YaHei UI"


def risk_palette(level: RiskLevel | str | None) -> tuple[str, str, str]:
    """Return (foreground, background, border) hex colors for a risk level."""
    if level is None:
        return (TEXT_SECONDARY, "#F8FAFC", BORDER_COLOR)
    try:
        rl = RiskLevel.from_value(level)
    except ValueError:
        return (TEXT_SECONDARY, "#F8FAFC", BORDER_COLOR)
    if rl == RiskLevel.HIGH:
        return (RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER)
    if rl == RiskLevel.MEDIUM:
        return (RISK_MEDIUM_FG, RISK_MEDIUM_BG, RISK_MEDIUM_BORDER)
    if rl == RiskLevel.LOW:
        return (RISK_LOW_FG, RISK_LOW_BG, RISK_LOW_BORDER)
    return (RISK_INFO_FG, RISK_INFO_BG, RISK_INFO_BORDER)


def status_palette(status: str) -> tuple[str, str, str]:
    """Return (foreground, background, border) hex colors for finding/checklist status."""
    mapping = {
        "待处理": ("#B45309", "#FEF3C7", "#FDE68A"),
        "已采纳": (SUCCESS_FG, SUCCESS_BG, SUCCESS_BORDER),
        "已忽略": ("#64748B", "#F1F5F9", "#CBD5E1"),
        "转法务": (RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER),
        "未核查": ("#64748B", "#F1F5F9", "#CBD5E1"),
        "通过": (SUCCESS_FG, SUCCESS_BG, SUCCESS_BORDER),
        "存在风险": (RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER),
        "不适用": ("#475569", "#F8FAFC", "#E2E8F0"),
    }
    return mapping.get(status, (TEXT_SECONDARY, "#F1F5F9", BORDER_COLOR))


def badge_style(fg: str, bg: str, border: str) -> str:
    return (
        f"color: {fg}; background-color: {bg}; border: 1px solid {border};"
        "border-radius: 10px; padding: 2px 10px; font-weight: 600; font-size: 12px;"
    )


def get_app_stylesheet() -> str:
    """Return the global Qt stylesheet for the enterprise desktop application."""
    return f"""
    QMainWindow, QDialog {{
        background-color: {APP_BG};
        color: {TEXT_PRIMARY};
        font-family: "{FONT_FAMILY}", "Microsoft YaHei", "PingFang SC", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        font-family: "{FONT_FAMILY}", "Microsoft YaHei", "PingFang SC", sans-serif;
        color: {TEXT_PRIMARY};
    }}

    /* Sidebar Navigation */
    QFrame#Sidebar {{
        background-color: {SIDEBAR_BG};
        border: none;
    }}

    QLabel#BrandTitle {{
        color: #FFFFFF;
        font-size: 17px;
        font-weight: 700;
        letter-spacing: 0.5px;
    }}

    QLabel#BrandSubtitle {{
        color: {SIDEBAR_MUTED};
        font-size: 11px;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        color: {SIDEBAR_TEXT};
        border: none;
        border-left: 3px solid transparent;
        border-radius: 6px;
        text-align: left;
        padding: 11px 14px;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#NavButton:hover {{
        background-color: {SIDEBAR_HOVER};
        color: #FFFFFF;
    }}

    QPushButton#NavButton[active="true"] {{
        background-color: {SIDEBAR_ACTIVE};
        color: #FFFFFF;
        border-left: 3px solid {SIDEBAR_ACCENT};
        font-weight: 700;
    }}

    QPushButton#SidebarFooterBtn {{
        background-color: #273549;
        color: {SIDEBAR_TEXT};
        border: 1px solid #334155;
        border-radius: 6px;
        padding: 9px 12px;
        text-align: left;
        font-size: 13px;
    }}

    QPushButton#SidebarFooterBtn:hover {{
        background-color: {SIDEBAR_HOVER};
        color: #FFFFFF;
    }}

    /* White Elevated Cards */
    QFrame#Card, QFrame#ToolbarCard, QFrame#DetailCard, QFrame#KpiCard {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_COLOR};
        border-radius: 10px;
    }}

    QFrame#EscalationBanner {{
        background-color: {RISK_HIGH_BG};
        border: 1px solid {RISK_HIGH_BORDER};
        border-left: 4px solid {RISK_HIGH_FG};
        border-radius: 8px;
    }}

    QFrame#SafeBanner {{
        background-color: {SUCCESS_BG};
        border: 1px solid {SUCCESS_BORDER};
        border-left: 4px solid {SUCCESS_FG};
        border-radius: 8px;
    }}

    QFrame#WarnBanner {{
        background-color: {RISK_MEDIUM_BG};
        border: 1px solid {RISK_MEDIUM_BORDER};
        border-left: 4px solid {RISK_MEDIUM_FG};
        border-radius: 8px;
    }}

    /* Typography Helpers */
    QLabel#PageTitle {{
        font-size: 18px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}

    QLabel#PageSubtitle {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}

    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}

    QLabel#MutedLabel {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}

    QLabel#KpiValue {{
        font-size: 22px;
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}

    QLabel#KpiTitle {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}

    /* Buttons */
    QPushButton {{
        background-color: {CARD_BG};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        border-radius: 6px;
        padding: 6px 14px;
        font-size: 13px;
        min-height: 22px;
    }}

    QPushButton:hover {{
        background-color: #F1F5F9;
        border-color: #94A3B8;
    }}

    QPushButton:pressed {{
        background-color: #E2E8F0;
    }}

    QPushButton:disabled {{
        background-color: #F1F5F9;
        color: #94A3B8;
        border-color: {BORDER_COLOR};
    }}

    QPushButton#PrimaryButton {{
        background-color: {PRIMARY_BLUE};
        color: #FFFFFF;
        border: 1px solid {PRIMARY_BLUE};
        font-weight: 600;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {PRIMARY_BLUE_HOVER};
        border-color: {PRIMARY_BLUE_HOVER};
    }}

    QPushButton#PrimaryButton:disabled {{
        background-color: #93C5FD;
        border-color: #93C5FD;
        color: #FFFFFF;
    }}

    QPushButton#AccentButton {{
        background-color: #0F766E;
        color: #FFFFFF;
        border: 1px solid #0F766E;
        font-weight: 600;
    }}

    QPushButton#AccentButton:hover {{
        background-color: #115E59;
        border-color: #115E59;
    }}

    QPushButton#DangerButton {{
        background-color: {RISK_HIGH_BG};
        color: {RISK_HIGH_FG};
        border: 1px solid {RISK_HIGH_BORDER};
        font-weight: 600;
    }}

    QPushButton#DangerButton:hover {{
        background-color: #FEE2E2;
    }}

    QPushButton#GhostButton {{
        background-color: {PRIMARY_BLUE_LIGHT};
        color: {PRIMARY_BLUE};
        border: 1px solid {RISK_LOW_BORDER};
        font-weight: 600;
    }}

    QPushButton#GhostButton:hover {{
        background-color: #DBEAFE;
    }}

    /* Inputs */
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
        background-color: {CARD_BG};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        border-radius: 6px;
        padding: 5px 10px;
        font-size: 13px;
        selection-background-color: #BFDBFE;
        selection-color: {TEXT_PRIMARY};
    }}

    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid {PRIMARY_BLUE};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {CARD_BG};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        selection-background-color: {PRIMARY_BLUE_LIGHT};
        selection-color: {PRIMARY_BLUE};
        outline: none;
    }}

    /* Tables & Lists */
    QTableWidget, QListWidget {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_COLOR};
        border-radius: 8px;
        gridline-color: #F1F5F9;
        outline: none;
    }}

    QTableWidget::item, QListWidget::item {{
        padding: 6px 8px;
        border-bottom: 1px solid #F1F5F9;
    }}

    QTableWidget::item:selected, QListWidget::item:selected {{
        background-color: {PRIMARY_BLUE_LIGHT};
        color: {TEXT_PRIMARY};
    }}

    QHeaderView::section {{
        background-color: #F8FAFC;
        color: {TEXT_SECONDARY};
        font-weight: 600;
        font-size: 12px;
        padding: 8px 10px;
        border: none;
        border-bottom: 1px solid {BORDER_COLOR};
        border-right: 1px solid #F1F5F9;
    }}

    /* Splitters */
    QSplitter::handle {{
        background-color: {BORDER_COLOR};
        border-radius: 2px;
    }}

    QSplitter::handle:horizontal {{
        width: 5px;
        margin: 4px 2px;
    }}

    QSplitter::handle:vertical {{
        height: 5px;
        margin: 2px 4px;
    }}

    QSplitter::handle:hover {{
        background-color: #94A3B8;
    }}

    /* Progress Bar */
    QProgressBar {{
        background-color: #E2E8F0;
        border: none;
        border-radius: 5px;
        height: 10px;
        text-align: center;
        font-size: 11px;
        color: {TEXT_PRIMARY};
    }}

    QProgressBar::chunk {{
        background-color: {PRIMARY_BLUE};
        border-radius: 5px;
    }}

    /* Scroll Area & Scrollbars */
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: #CBD5E1;
        border-radius: 4px;
        min-height: 30px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: #94A3B8;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:horizontal {{
        background: #CBD5E1;
        border-radius: 4px;
        min-width: 30px;
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    /* Status Bar & Menus */
    QStatusBar {{
        background-color: {CARD_BG};
        border-top: 1px solid {BORDER_COLOR};
        color: {TEXT_SECONDARY};
        font-size: 12px;
        padding: 2px 8px;
    }}

    QMenu {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER_STRONG};
        border-radius: 8px;
        padding: 4px;
    }}

    QMenu::item {{
        padding: 7px 20px;
        border-radius: 4px;
    }}

    QMenu::item:selected {{
        background-color: {PRIMARY_BLUE_LIGHT};
        color: {PRIMARY_BLUE};
    }}

    QCheckBox {{
        spacing: 6px;
        font-size: 13px;
        color: {TEXT_PRIMARY};
    }}

    QTabWidget::pane {{
        border: 1px solid {BORDER_COLOR};
        border-radius: 8px;
        background-color: {CARD_BG};
    }}

    QTabBar::tab {{
        background-color: #F1F5F9;
        color: {TEXT_SECONDARY};
        padding: 8px 16px;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        margin-right: 4px;
    }}

    QTabBar::tab:selected {{
        background-color: {CARD_BG};
        color: {PRIMARY_BLUE};
        font-weight: 700;
        border: 1px solid {BORDER_COLOR};
        border-bottom: none;
    }}
    """
