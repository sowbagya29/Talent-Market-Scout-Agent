"""Enterprise Intelligence design system tokens, icons, and reusable UI components."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Literal

import streamlit as st

# Strict Enterprise Intelligence - Light Theme design tokens
TOKENS: dict[str, str] = {
    "navy": "#17243A",
    "indigo": "#4356A6",
    "indigo_hover": "#374891",
    "bg_main": "#F5F6F8",
    "surface": "#FFFFFF",
    "text_primary": "#202B3C",
    "text_secondary": "#64748B",
    "border": "#E3E7ED",
    "success": "#16836B",
    "warning": "#D69A35",
    "error": "#C65353",
}

StatusTone = Literal["success", "warning", "error", "neutral", "indigo"]

# Crisp Lucide-style inline SVG paths (stroke-width 1.75, 24x24 viewBox)
_ICON_PATHS: dict[str, str] = {
    "layout-dashboard": (
        '<rect width="7" height="9" x="3" y="3" rx="1"/>'
        '<rect width="7" height="5" x="14" y="3" rx="1"/>'
        '<rect width="7" height="9" x="14" y="12" rx="1"/>'
        '<rect width="7" height="5" x="3" y="16" rx="1"/>'
    ),
    "file-plus": (
        '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
        '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
        '<path d="M9 15h6"/>'
        '<path d="M12 18v-6"/>'
    ),
    "history": (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M12 7v5l4 2"/>'
    ),
    "bar-chart-3": (
        '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>'
    ),
    "file-text": (
        '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
        '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
        '<path d="M10 9H8"/>'
        '<path d="M16 13H8"/>'
        '<path d="M16 17H8"/>'
    ),
    "settings": (
        '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25'
        "a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73"
        "l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73"
        "l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25"
        "a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18"
        "a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73"
        "l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5"
        "a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38"
        "a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25"
        'a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "alert-triangle": (
        '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
        '<path d="M12 9v4"/>'
        '<path d="M12 17h.01"/>'
    ),
    "check-circle": ('<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/>'),
    "info": ('<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'),
    "folder-search": (
        '<path d="M10.7 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9'
        'a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H20a2 2 0 0 1 2 2v4.1"/>'
        '<path d="m21 21-1.9-1.9"/>'
        '<circle cx="17" cy="17" r="3"/>'
    ),
    "compass": (
        '<circle cx="12" cy="12" r="10"/>'
        '<polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>'
    ),
}


@dataclass(frozen=True)
class MetricCardData:
    """Data container for a factual overview metric tile."""

    label: str
    value: str
    helper: str
    tone: StatusTone = "neutral"


def lucide_icon(name: str, size: int = 18, color: str = "currentColor") -> str:
    """Return an inline Lucide-style SVG icon string."""
    paths = _ICON_PATHS.get(name, _ICON_PATHS["info"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.75" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f"{paths}</svg>"
    )


def inject_design_system() -> None:
    """Inject Inter typography, Enterprise Light Theme palette, and component styles."""
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        :root {{
            --tms-navy: {TOKENS["navy"]};
            --tms-indigo: {TOKENS["indigo"]};
            --tms-indigo-hover: {TOKENS["indigo_hover"]};
            --tms-bg: {TOKENS["bg_main"]};
            --tms-surface: {TOKENS["surface"]};
            --tms-text: {TOKENS["text_primary"]};
            --tms-text-muted: {TOKENS["text_secondary"]};
            --tms-border: {TOKENS["border"]};
            --tms-success: {TOKENS["success"]};
            --tms-warning: {TOKENS["warning"]};
            --tms-error: {TOKENS["error"]};
        }}

        html, body, [class*="css"] {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            color: var(--tms-text);
        }}

        .stApp {{
            background-color: var(--tms-bg);
            color: var(--tms-text);
        }}

        /* Preserve transparent header so mobile sidebar toggle stays accessible */
        [data-testid="stHeader"] {{
            background: transparent;
            border-bottom: none;
        }}

        #MainMenu, footer {{
            visibility: hidden;
        }}

        .block-container {{
            padding-top: 2rem;
            padding-bottom: 3rem;
            max-width: 1180px;
        }}

        /* Dark Navy Sidebar */
        [data-testid="stSidebar"] {{
            background-color: var(--tms-navy);
            border-right: 1px solid #1E2E4A;
        }}

        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] span {{
            color: #CBD5E1;
        }}

        [data-testid="stSidebar"] .stButton > button {{
            width: 100%;
            justify-content: flex-start;
            text-align: left;
            border-radius: 6px;
            font-size: 0.875rem;
            font-weight: 500;
            padding: 0.55rem 0.85rem;
            min-height: 2.4rem;
            box-shadow: none;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="secondary"] {{
            background-color: transparent;
            color: #CBD5E1;
            border: 1px solid transparent;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {{
            background-color: rgba(255, 255, 255, 0.08);
            color: #FFFFFF;
            border-color: transparent;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="primary"] {{
            background-color: var(--tms-indigo);
            color: #FFFFFF;
            border: 1px solid var(--tms-indigo);
        }}

        [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {{
            background-color: var(--tms-indigo-hover);
            border-color: var(--tms-indigo-hover);
        }}

        /* Workspace Buttons */
        .main .stButton > button[kind="primary"],
        .main [data-testid="stFormSubmitButton"] > button {{
            background-color: var(--tms-indigo);
            color: #FFFFFF;
            border: 1px solid var(--tms-indigo);
            border-radius: 6px;
            font-weight: 500;
            font-size: 0.875rem;
            padding: 0.5rem 1rem;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.06);
        }}

        .main .stButton > button[kind="primary"]:hover,
        .main [data-testid="stFormSubmitButton"] > button:hover {{
            background-color: var(--tms-indigo-hover);
            border-color: var(--tms-indigo-hover);
            color: #FFFFFF;
        }}

        .main .stButton > button[kind="secondary"] {{
            background-color: var(--tms-surface);
            color: var(--tms-text);
            border: 1px solid var(--tms-border);
            border-radius: 6px;
            font-weight: 500;
            font-size: 0.875rem;
            padding: 0.5rem 1rem;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.03);
        }}

        .main .stButton > button[kind="secondary"]:hover {{
            background-color: #F8FAFC;
            border-color: #CBD5E1;
        }}

        /* Form Container */
        [data-testid="stForm"] {{
            background-color: var(--tms-surface);
            border: 1px solid var(--tms-border);
            border-radius: 8px;
            padding: 1.5rem;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.04);
        }}

        /* Typography & Hierarchy */
        .tms-brand {{
            display: flex;
            align-items: center;
            gap: 0.65rem;
            padding: 0.25rem 0 1rem 0;
            border-bottom: 1px solid rgba(255, 255, 255, 0.12);
            margin-bottom: 1rem;
        }}

        .tms-brand-mark {{
            width: 32px;
            height: 32px;
            border-radius: 6px;
            background-color: var(--tms-indigo);
            color: #FFFFFF;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }}

        .tms-brand-title {{
            font-size: 0.95rem;
            font-weight: 600;
            color: #FFFFFF;
            line-height: 1.25;
            letter-spacing: -0.01em;
        }}

        .tms-brand-sub {{
            font-size: 0.72rem;
            font-weight: 400;
            color: #94A3B8;
            line-height: 1.25;
        }}

        .tms-sidebar-section {{
            font-size: 0.68rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #94A3B8;
            margin: 0.5rem 0 0.5rem 0.25rem;
        }}

        .tms-sidebar-footer {{
            margin-top: 1.5rem;
            padding-top: 0.9rem;
            border-top: 1px solid rgba(255, 255, 255, 0.12);
            font-size: 0.75rem;
            color: #94A3B8;
            line-height: 1.5;
        }}

        .tms-page-header {{
            margin-bottom: 1.25rem;
        }}

        .tms-page-title {{
            font-size: 1.5rem;
            font-weight: 600;
            color: var(--tms-text);
            letter-spacing: -0.02em;
            line-height: 1.25;
            margin: 0;
        }}

        .tms-page-subtitle {{
            font-size: 0.92rem;
            font-weight: 400;
            color: var(--tms-text-muted);
            margin-top: 0.35rem;
            margin-bottom: 0;
            line-height: 1.5;
        }}

        .tms-section-title {{
            font-size: 0.95rem;
            font-weight: 600;
            color: var(--tms-text);
            margin: 1.5rem 0 0.75rem 0;
            letter-spacing: -0.01em;
        }}

        /* Surfaces & Cards */
        .tms-card {{
            background-color: var(--tms-surface);
            border: 1px solid var(--tms-border);
            border-radius: 8px;
            padding: 1.15rem 1.25rem;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.04);
        }}

        .tms-metric-card {{
            background-color: var(--tms-surface);
            border: 1px solid var(--tms-border);
            border-radius: 8px;
            padding: 1rem 1.15rem;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.04);
            height: 100%;
        }}

        .tms-metric-label {{
            font-size: 0.78rem;
            font-weight: 500;
            color: var(--tms-text-muted);
            margin-bottom: 0.4rem;
        }}

        .tms-metric-value {{
            font-size: 1.35rem;
            font-weight: 600;
            color: var(--tms-text);
            font-variant-numeric: tabular-nums;
            line-height: 1.25;
            margin-bottom: 0.3rem;
        }}

        .tms-metric-helper {{
            font-size: 0.78rem;
            color: var(--tms-text-muted);
            line-height: 1.4;
        }}

        /* Banners */
        .tms-banner {{
            display: flex;
            align-items: flex-start;
            gap: 0.75rem;
            padding: 0.9rem 1rem;
            border-radius: 6px;
            border: 1px solid var(--tms-border);
            background-color: var(--tms-surface);
            margin-bottom: 1rem;
            font-size: 0.875rem;
            line-height: 1.5;
        }}

        .tms-banner-warning {{
            border-left: 3px solid var(--tms-warning);
            background-color: #FFFDF8;
        }}

        .tms-banner-error {{
            border-left: 3px solid var(--tms-error);
            background-color: #FEF9F9;
        }}

        .tms-banner-success {{
            border-left: 3px solid var(--tms-success);
            background-color: #F7FCFA;
        }}

        .tms-banner-info {{
            border-left: 3px solid var(--tms-indigo);
            background-color: #F9FAFD;
        }}

        .tms-banner-title {{
            font-weight: 600;
            color: var(--tms-text);
            margin-bottom: 0.15rem;
        }}

        .tms-banner-body {{
            color: var(--tms-text-muted);
        }}

        /* Badges */
        .tms-badge {{
            display: inline-flex;
            align-items: center;
            padding: 0.15rem 0.5rem;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 500;
            border: 1px solid transparent;
            font-variant-numeric: tabular-nums;
        }}

        .tms-badge-success {{
            color: #0F6250;
            background-color: #ECF7F4;
            border-color: #BCE3D9;
        }}

        .tms-badge-warning {{
            color: #8F6214;
            background-color: #FDF7EA;
            border-color: #F2DFB4;
        }}

        .tms-badge-error {{
            color: #983535;
            background-color: #FDF1F1;
            border-color: #F0CACA;
        }}

        .tms-badge-neutral {{
            color: var(--tms-text-muted);
            background-color: #F1F5F9;
            border-color: var(--tms-border);
        }}

        .tms-badge-indigo {{
            color: var(--tms-indigo);
            background-color: #EEF1FA;
            border-color: #D2DAF1;
        }}

        /* Empty State */
        .tms-empty-state {{
            background-color: var(--tms-surface);
            border: 1px solid var(--tms-border);
            border-radius: 8px;
            padding: 2.25rem 1.5rem;
            text-align: center;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.04);
        }}

        .tms-empty-icon {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 40px;
            height: 40px;
            border-radius: 6px;
            background-color: #F1F5F9;
            color: var(--tms-text-muted);
            margin-bottom: 0.75rem;
        }}

        .tms-empty-title {{
            font-size: 0.95rem;
            font-weight: 600;
            color: var(--tms-text);
            margin-bottom: 0.35rem;
        }}

        .tms-empty-desc {{
            font-size: 0.86rem;
            color: var(--tms-text-muted);
            max-width: 540px;
            margin: 0 auto;
            line-height: 1.5;
        }}

        /* Enterprise Data Table */
        .tms-table-wrap {{
            background-color: var(--tms-surface);
            border: 1px solid var(--tms-border);
            border-radius: 8px;
            overflow-x: auto;
            box-shadow: 0 1px 2px rgba(23, 36, 58, 0.04);
        }}

        table.tms-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.86rem;
            font-variant-numeric: tabular-nums;
        }}

        table.tms-table thead th {{
            background-color: #F8FAFC;
            color: var(--tms-text-muted);
            font-size: 0.74rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            text-align: left;
            padding: 0.7rem 1rem;
            border-bottom: 1px solid var(--tms-border);
        }}

        table.tms-table tbody td {{
            padding: 0.78rem 1rem;
            border-bottom: 1px solid var(--tms-border);
            color: var(--tms-text);
            vertical-align: middle;
        }}

        table.tms-table tbody tr:last-child td {{
            border-bottom: none;
        }}

        @media (max-width: 768px) {{
            .block-container {{
                padding-top: 1.25rem;
                padding-left: 1rem;
                padding-right: 1rem;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    """Render a consistent enterprise page heading and subtitle."""
    st.markdown(
        f"""
        <div class="tms-page-header">
            <h1 class="tms-page-title">{html.escape(title)}</h1>
            <p class="tms-page-subtitle">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_title(title: str) -> None:
    """Render a structured section heading."""
    st.markdown(
        f'<h2 class="tms-section-title">{html.escape(title)}</h2>',
        unsafe_allow_html=True,
    )


def render_banner(title: str, body: str, tone: StatusTone = "info") -> None:
    """Render an enterprise status or configuration notice banner."""
    icon_map = {
        "success": ("check-circle", TOKENS["success"]),
        "warning": ("alert-triangle", TOKENS["warning"]),
        "error": ("alert-triangle", TOKENS["error"]),
        "info": ("info", TOKENS["indigo"]),
        "indigo": ("info", TOKENS["indigo"]),
        "neutral": ("info", TOKENS["text_secondary"]),
    }
    icon_name, icon_color = icon_map.get(tone, ("info", TOKENS["indigo"]))
    css_tone = "info" if tone in ("indigo", "neutral") else tone
    st.markdown(
        f"""
        <div class="tms-banner tms-banner-{css_tone}">
            <div style="margin-top: 1px; flex-shrink: 0;">
                {lucide_icon(icon_name, size=18, color=icon_color)}
            </div>
            <div>
                <div class="tms-banner-title">{html.escape(title)}</div>
                <div class="tms-banner-body">{html.escape(body)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def status_badge(label: str, tone: StatusTone = "neutral") -> str:
    """Return an HTML status pill badge with escaped text."""
    return f'<span class="tms-badge tms-badge-{tone}">{html.escape(label)}</span>'


def render_metric_grid(cards: list[MetricCardData]) -> None:
    """Render a responsive row of factual overview metric cards."""
    if not cards:
        return
    cols = st.columns(len(cards), gap="medium")
    tone_colors = {
        "success": TOKENS["success"],
        "warning": TOKENS["warning"],
        "error": TOKENS["error"],
        "indigo": TOKENS["indigo"],
        "neutral": TOKENS["text_primary"],
    }
    for col, card in zip(cols, cards, strict=True):
        value_color = tone_colors.get(card.tone, TOKENS["text_primary"])
        with col:
            st.markdown(
                f"""
                <div class="tms-metric-card">
                    <div class="tms-metric-label">{html.escape(card.label)}</div>
                    <div class="tms-metric-value" style="color: {value_color};">
                        {html.escape(card.value)}
                    </div>
                    <div class="tms-metric-helper">{html.escape(card.helper)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_empty_state(title: str, description: str, icon_name: str = "folder-search") -> None:
    """Render an enterprise empty-state container."""
    st.markdown(
        f"""
        <div class="tms-empty-state">
            <div class="tms-empty-icon">
                {lucide_icon(icon_name, size=20, color=TOKENS["text_secondary"])}
            </div>
            <div class="tms-empty-title">{html.escape(title)}</div>
            <div class="tms-empty-desc">{html.escape(description)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_data_table(
    headers: list[str], rows: list[list[str]], *, raw_html_cells: bool = False
) -> None:
    """Render a clean tabular-numerals enterprise HTML table."""
    th_html = "".join(f"<th>{html.escape(header)}</th>" for header in headers)
    body_rows: list[str] = []
    for row in rows:
        cells = "".join(f"<td>{cell if raw_html_cells else html.escape(cell)}</td>" for cell in row)
        body_rows.append(f"<tr>{cells}</tr>")
    st.markdown(
        f"""
        <div class="tms-table-wrap">
            <table class="tms-table">
                <thead><tr>{th_html}</tr></thead>
                <tbody>{"".join(body_rows)}</tbody>
            </table>
        </div>
        """,
        unsafe_allow_html=True,
    )
