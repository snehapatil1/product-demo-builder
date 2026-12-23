"""Shared DemoPro presentation helpers for Streamlit pages.

Call set_page_config before any of these rendering helpers.
"""
from base64 import b64encode
from html import escape
from pathlib import Path

import streamlit as st

_ICON = Path(__file__).resolve().parent.parent / "assets" / "demopro-icon.png"


def page_icon() -> str:
    """Return the approved icon path for st.set_page_config(page_icon=...)."""
    return str(_ICON)


def inject_brand_css() -> None:
    """Apply shared colors, navigation styling, and full-width headers."""
    st.markdown("""
<style>
:root { --dp-navy: #09244b; --dp-blue: #1267ed; --dp-green: #59c94c;
        --dp-ink: #0b274a; --dp-muted: #637895; --dp-border: #dce7f4; }
.stApp { background: #f5f8fd; color: var(--dp-ink); }
section[data-testid="stSidebar"] { background: linear-gradient(165deg,#071e41,#103769 84%,#0d2d53); }
section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] a { color: #d6e5f9; }
.demopro-brand { display: flex; align-items: center; gap: 10px; color: white;
                 font-size: 23px; font-weight: 800; letter-spacing: -.7px; }
.demopro-brand img { width: 42px; height: 36px; object-fit: cover; border-radius: 9px; }
.demopro-brand .pro { color: #4ab0ff; }
.demopro-brand-sub { color: #89aad0; font-size: 9px; font-weight: 700;
                     letter-spacing: 1.45px; margin: 7px 0 20px; }
.demopro-header { width: 100%; text-align: center; margin: 0 auto 1.5rem; }
[data-testid="stSidebarNav"] {padding-top:22px;}
[data-testid="stSidebarContent"] {padding:0 8px!important;}
[data-testid="stSidebarNavItems"] {padding:0!important;}
[data-testid="stSidebarUserContent"] {padding:12px 10px 24px;}
[data-testid="stSidebarNavLink"] {display:flex;align-items:center;gap:12px;}
[data-testid="stSidebarNavLink"]::before {content:"";width:20px;height:20px;flex:none;background-size:20px 20px;background-repeat:no-repeat;}
[data-testid="stSidebarNavLink"][href$="/"]::before {background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23F2F6FF' stroke-width='1.8'%3E%3Cpath d='M3 10l9-7 9 7v11h-6v-7H9v7H3z'/%3E%3C/svg%3E");}
[data-testid="stSidebarNavLink"][href$="/Setup"]::before {background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23F2F6FF' stroke-width='1.8'%3E%3Cpath d='M3 7h5m4 0h9M3 17h10m4 0h4'/%3E%3Ccircle cx='10' cy='7' r='2'/%3E%3Ccircle cx='15' cy='17' r='2'/%3E%3C/svg%3E");}
[data-testid="stSidebarNavLink"][href$="/Review"]::before {background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23F2F6FF' stroke-width='1.8'%3E%3Cpath d='M5 3l16 9-16 9z'/%3E%3C/svg%3E");}
[data-testid="stSidebarNavLink"][href$="/Output"]::before {background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23F2F6FF' stroke-width='1.8'%3E%3Crect x='2' y='5' width='14' height='14' rx='2'/%3E%3Cpath d='M16 9l6-3v12l-6-3z'/%3E%3C/svg%3E");}
[data-testid="stSidebarNavLink"] {padding:10px 12px;border-radius:8px;margin:3px 0;}
[data-testid="stSidebarNavLink"] span {color:#F2F6FF;font-size:14px;font-weight:550;}
[data-testid="stSidebarNavLink"][aria-current="page"] {background:#1869D1;box-shadow:0 3px 8px #00000012;}
[data-testid="stSidebarNavLink"]:not([aria-current="page"]):hover {background:#17416B;}
[data-testid="stSidebarNavLink"]:focus-visible {outline:2px solid white;outline-offset:-2px;}
[data-testid="stSidebarCollapseButton"] button {color:white;}
[data-testid="stSidebar"] [data-testid="stText"] {color:white;}
.demopro-header h1 { color: var(--dp-navy); margin: 0; padding: 0; font-size:30px; line-height:1.15; font-weight:800; letter-spacing:-1.15px; }
@media(max-width:750px) { .demopro-header h1 {font-size:25px;} }
.demopro-header p { color: var(--dp-muted); margin: .45rem 0 0; }
/* The shell owns geometry; page styles loaded later own their panels. Scope
   these rules to the branded app rather than overriding widget layouts. */
body:has(.demopro-header) .stApp {
    font-family:Inter,"Segoe UI",Arial,sans-serif;
    & [data-testid="stSidebar"][data-collapsed="false"] {
        width:222px!important; min-width:222px!important; max-width:222px!important;
    }
    & [data-testid="stSidebarContent"] {
        display:grid; grid-template-columns:minmax(0,1fr); grid-template-rows:auto auto 1fr;
        padding:0 15px!important;
    }
    & [data-testid="stSidebarHeader"] {grid-area:1/1;align-self:start;z-index:1;background:transparent;pointer-events:none;}
    & [data-testid="stSidebarHeader"] button {pointer-events:auto;}
    & [data-testid="stSidebarNav"] {grid-area:2/1;padding:0;}
    & [data-testid="stSidebarNavItems"] {gap:7px;}
    & [data-testid="stSidebarNavLink"] {margin:0;padding:13px 14px;border-radius:10px;gap:13px;}
    & [data-testid="stSidebarNavLink"] span {color:#d6e5f9;font-weight:650;}
    & [data-testid="stSidebarNavLink"][aria-current="page"],
    & [data-testid="stSidebarNavLink"][aria-current="page"]:hover {background:#166bea!important;}
    & [data-testid="stSidebarNavLink"][aria-current="page"] span {color:white;}
    & [data-testid="stSidebarUserContent"],
    & [data-testid="stSidebarUserContent"] :has(.demopro-brand):not([data-testid="stElementContainer"]) {display:contents;}
    & [data-testid="stElementContainer"]:has(.demopro-brand) {grid-area:1/1;padding:25px 7px 0;pointer-events:none;}
    & .demopro-brand {gap:9px;line-height:35px;white-space:nowrap;}
    & .demopro-brand img {width:35px;height:35px;border-radius:11px;}
    & .demopro-brand-sub {margin:8px 0 23px;line-height:11px;}
    & [data-testid="stLayoutWrapper"]:has(> :is(.st-key-setup_sidebar_project,.st-key-review_sidebar_project,.st-key-output_sidebar_project)) {align-self:start;height:auto!important;}
    & :is(.st-key-setup_sidebar_project,.st-key-review_sidebar_project,.st-key-output_sidebar_project) {align-self:start;height:auto!important;min-height:0!important;flex:0 0 auto!important;margin:24px 0;min-width:0;}
    & [data-testid="stHeader"] {background:transparent;pointer-events:none;}
    & [data-testid="stHeader"] :is(button,a,[role="button"]) {pointer-events:auto;}
    & [data-testid="stMainBlockContainer"] {max-width:1370px;padding:23px 34px 45px;}
    & [data-testid="stElementContainer"]:has(style):not(:has(button,input,iframe)) {display:none;}
    & .demopro-header {margin:0;min-height:80px;}
    & .demopro-header h1 {color:var(--dp-navy);font:700 36px/1.15 Inter,"Segoe UI",Arial,sans-serif;letter-spacing:-.8px;padding:0;margin:0;text-align:center;}
    & .demopro-header p {font:400 15px/1.45 Inter,"Segoe UI",Arial,sans-serif;color:#60728a;margin:8px 0 0;}
    & .demopro-header::after {content:"";display:block;width:45px;height:3px;margin:13px auto 0;border-radius:9px;background:linear-gradient(90deg,#1369ec,#55cb6b);}
    & [data-testid="stMain"] button[kind="primary"]:enabled {background:var(--dp-blue);border-color:var(--dp-blue);color:white;}
    & [data-testid="stMain"] button[kind="primary"]:enabled:hover {background:#0955d5;}
    & [data-testid="stMain"] button[kind="primary"]:enabled p {color:inherit;}
    /* Consistent brand accents; page-specific selectors otherwise win the cascade. */
    & [data-testid="stSidebarNavLink"][aria-current="page"] {box-shadow:inset 4px 0 #70e26d,0 3px 10px #001c3d55!important;}
    & .demopro-brand {font-size:25px;}
    & .demopro-brand img {width:38px;height:38px;}
    & :is(.st-key-setup_project_heading,.st-key-setup_steps_heading,.st-key-setup_docs_heading,.st-key-setup_brief_heading,.pdb-readiness-title,.st-key-output_current_heading,.st-key-output_details_heading,.st-key-output_history_heading) {
        background:linear-gradient(115deg,#dceeff 0%,#c9e6ff 89%,#77dfa0 89%,#61d681 100%)!important;
    }
    & :is(.st-key-review_controls_heading,.st-key-review_segments_heading) {border-bottom:3px solid #79dba0!important;}
}
@media(max-width:750px) {
    body:has(.demopro-header) .stApp [data-testid="stMainBlockContainer"] {padding:52px 14px 24px;}
    body:has(.demopro-header) .stApp .demopro-header h1 {font-size:25px;}
}
</style>
""", unsafe_allow_html=True)


def render_header(title: str, subtitle: str) -> None:
    """Render a centered title and subtitle, safely escaping caller text."""
    st.markdown(
        f'<div class="demopro-header"><h1>{escape(title)}</h1>'
        f'<p>{escape(subtitle)}</p></div>', unsafe_allow_html=True
    )


def render_sidebar_brand() -> None:
    """Render the approved icon and DemoPro wordmark in the sidebar."""
    image = b64encode(_ICON.read_bytes()).decode("ascii")
    st.sidebar.markdown(
        '<div class="demopro-brand">'
        f'<img src="data:image/png;base64,{image}" alt="DemoPro logo">'
        '<span>Demo<span class="pro">Pro</span></span></div>'
        '<div class="demopro-brand-sub">PRODUCT DEMO STUDIO</div>',
        unsafe_allow_html=True,
    )
