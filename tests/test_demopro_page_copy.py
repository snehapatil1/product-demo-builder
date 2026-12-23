from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_page_copy_and_dashboard_controls():
    for file, title, subtitle in [
        ('app.py','Your Demo Studio','Your workspace for creating, refining, and managing professional product demos.'),
        ('pages/1_Setup.py','Create Your Demo','Define your product, map the walkthrough, and prepare everything for recording.'),
        ('pages/2_Review.py','Review & Build','Capture your workflow, refine the narration, and turn approved scenes into a finished video.'),
        ('pages/3_Output.py','Your Demo Library','Preview your videos, download exports, and manage saved versions.'),
    ]:
        text = (ROOT / file).read_text(encoding='utf8')
        assert f'render_header("{title}", "{subtitle}")' in text
    app=(ROOT/'app.py').read_text(encoding='utf8')
    assert 'See How It Works' not in app and 'Close walkthrough' not in app
    for nav in ('Dashboard','Setup','Review','Output'):
        assert f'title="{nav}"' in app
