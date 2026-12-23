"""Guard the Review page's Setup-aligned visual treatment."""
from pathlib import Path

REVIEW = (Path(__file__).resolve().parents[1] / "pages" / "2_Review.py").read_text(encoding="utf-8")


def test_review_uses_shared_title_and_subtitle():
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    import tempfile
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as data, patch('config.DATA_DIR', Path(data)):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'pages/2_Review.py')).run(timeout=30)
    assert not app.exception
    heroes = [m.value for m in app.markdown if '<div class="demopro-header">' in m.value]
    assert len(heroes) == 1
    assert '<h1>Review &amp; Build</h1>' in heroes[0]
    assert '<p>Capture your workflow, refine the narration, and turn approved scenes into a finished video.</p>' in heroes[0]


def test_both_review_section_headings_use_setup_number_style():
    assert 'with st.container(key="review_segments_heading"):' in REVIEW
    assert '.st-key-review_controls_heading,.st-key-review_segments_heading' in REVIEW
    assert 'background:var(--pdb-blue);color:white;border-radius:50%' in REVIEW
