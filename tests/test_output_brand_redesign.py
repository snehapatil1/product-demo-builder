"""Output redesign contracts using disposable project data."""
from pathlib import Path
import sys
import types

import config
from core import storage
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '3_Output.py'


def test_shared_brand_and_output_controls_in_isolated_project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('visual')
    storage.write_project('visual', {'demo_name': 'Visual project'})
    storage.write_brief('visual', {})
    calls = []
    brand = types.ModuleType('core.ui_brand')
    brand.inject_brand_css = lambda: calls.append('css')
    brand.render_sidebar_brand = lambda: calls.append('sidebar')
    brand.render_header = lambda title, subtitle: calls.append((title, subtitle))
    brand.page_icon = lambda: '🎬'
    monkeypatch.setitem(sys.modules, 'core.ui_brand', brand)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert 'css' in calls and 'sidebar' in calls
    assert any(isinstance(call, tuple) and call[0] == 'Your Demo Library' for call in calls)
    assert {s.label for s in app.selectbox} >= {'Select Project', 'Version', 'Export Preset'}
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
