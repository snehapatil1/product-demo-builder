"""Streamlit entry point: the home page. Run with `streamlit run app.py`."""
import streamlit as st
from html import escape
from pathlib import Path

from core import storage

from core.dashboard import render_preview, render_projects_table, project_status, request_setup
from core.ui_brand import page_icon, inject_brand_css, render_header, render_sidebar_brand


def open_setup(target=None):
    request_setup(st.session_state, target)
    st.switch_page("pages/1_Setup.py")

def _dashboard():
    st.set_page_config(page_title="Dashboard · DemoPro", page_icon=page_icon(), layout="wide")
    inject_brand_css()
    render_sidebar_brand()
    with st.container(key="dashboard_page"):
        st.html(Path(__file__).parent / 'assets/dashboard/dashboard.css')
        render_header("Your Demo Studio", "Your workspace for creating, refining, and managing professional product demos.")
        with st.container(key="dashboard_hero"):
            copy, preview = st.columns([2, 3], vertical_alignment="center")
            with copy:
                st.html('<span class="dp-kicker">MEET DEMOPRO</span>')
                st.header("From workflow to polished video.")
                st.write("Set up your walkthrough, capture real interactions, refine the AI-assisted narration, and export a demo your team can share.")
                with st.container(horizontal=True, gap="small", key="dashboard_ctas"):
                    if st.button("Create a Demo", type="primary", icon=":material/add:"):
                        open_setup()

            with preview:
                render_preview()
        with st.container(key="dashboard_screens"):
            st.html('<div class="dp-section"><h3>How DemoPro Works</h3><small>One connected workflow, from setup to delivery</small></div>')
            setup, capture, review, output = st.columns(4)
            with setup:
                st.page_link("pages/1_Setup.py", label="Setup", icon=":material/tune:")
                st.caption("Add the URL, instructions, documentation and demo brief.")
            with capture:
                st.page_link("pages/2_Review.py", label="Record & Script", icon=":material/crop_free:")
                st.caption("Capture the website and generate narrated segments.")
            with review:
                st.page_link("pages/2_Review.py", label="Review & Build", icon=":material/description:")
                st.caption("Edit, approve and render a complete demo.")
            with output:
                st.page_link("pages/3_Output.py", label="Output & History", icon=":material/download:")
                st.caption("Play, download captions and manage versions.")
        with st.container(key="dashboard_projects"):
            with st.container(key="dashboard_project_header"):
                title, search, new = st.columns([5, 1.8, 1], vertical_alignment="center")
                title.html('<h3>Your Projects</h3><small>Pick up where you left off, or start a new walkthrough.</small>')
                query = search.text_input("Search projects", placeholder="Search projects", label_visibility="collapsed").strip().casefold()
                if new.button("New project", type="primary", width="stretch", icon=":material/add:"):
                    open_setup()
            try:
                projects = storage.list_projects()
            except (OSError, ValueError, TypeError, AttributeError):
                st.error("Could not list saved projects. Check project metadata and folder permissions.")
                return
            shown = 0
            st.html('<div class="dp-table-head"><span>Project</span><span>Created</span><span>Status</span><span>Action</span></div>')
            for project in projects:
                pid = project["project_id"]
                name = project["demo_name"] or "Untitled demo"
                status = project_status(pid)
                if query not in f'{name} {pid} {status}'.casefold():
                    continue
                shown += 1
                with st.container(key=f"dashboard_row_{pid}"):
                    title, date, stage, action = st.columns([4, 2.5, 2.3, .8], vertical_alignment="center")
                    title.html(f'<div class="dp-project"><b>{escape(name)}</b><small>{escape(pid)}</small></div>')
                    date.html(f'<span class="dp-date">{escape(str(project["created_at"] or "—")[:10])}</span>')
                    stage.html(f'<span class="dp-status">{escape(status)}</span>')
                    if action.button("Open", key=f"dashboard_open_{pid}", help="Open this project in Setup"):
                        open_setup(pid)
            if not shown:
                st.info("No matching projects." if projects else "No projects yet. Create a demo to get started.")


st.navigation([
    st.Page(_dashboard, title="Dashboard", default=True),
    st.Page("pages/1_Setup.py", title="Setup", url_path="Setup"),
    st.Page("pages/2_Review.py", title="Review", url_path="Review"),
    st.Page("pages/3_Output.py", title="Output", url_path="Output"),
]).run()
