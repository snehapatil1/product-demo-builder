from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_dashboard_accent_design_tokens_and_cards():
    css = (ROOT / 'assets/dashboard/dashboard.css').read_text(encoding='utf8')
    assert '--dp-lime:' in css
    assert '.st-key-dashboard_screens [data-testid="stColumn"]::after' in css
    assert 'min-height:46px' in css
