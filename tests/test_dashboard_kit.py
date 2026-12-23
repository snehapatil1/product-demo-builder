from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_dashboard_title_and_subtitle():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert any('Your Demo Studio' in item.value and 'Your workspace for creating, refining, and managing professional product demos.' in item.value for item in app.markdown)


def test_dashboard_has_single_create_action():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert sum(button.label == "Create a Demo" for button in app.button) == 1
    assert not any(button.label in ("See How It Works", "Close walkthrough") for button in app.button)
