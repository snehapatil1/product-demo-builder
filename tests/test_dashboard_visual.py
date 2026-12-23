"""Dashboard-specific visual shell regression checks."""
from pathlib import Path


def test_dashboard_has_scoped_visual_shell_and_native_navigation():
    source = (Path(__file__).resolve().parents[1] / 'app.py').read_text(encoding='utf-8')
    assert 'key="dashboard_page"' in source
    css = (Path(__file__).resolve().parents[1] / 'assets/dashboard/dashboard.css').read_text(encoding='utf-8')
    assert 'body:has(.st-key-dashboard_page)' in css
    assert 'key="dashboard_screens"' in source
    assert 'key="dashboard_projects"' in source
    for page in ('1_Setup.py', '2_Review.py', '3_Output.py'):
        assert f'st.page_link("pages/{page}"' in source
