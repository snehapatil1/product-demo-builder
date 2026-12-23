"""Setup uses the shared brand and keeps project controls outside its hero."""
import ast
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '1_Setup.py'


def test_setup_uses_shared_brand_components():
    tree = ast.parse(PAGE.read_text(encoding='utf-8'))
    calls = {node.func.id for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert {'inject_brand_css', 'render_header', 'render_sidebar_brand', 'page_icon'} <= calls
    source = PAGE.read_text(encoding='utf-8')
    assert 'pdb-hero-icon' not in source
    assert 'I understand that this permanently deletes the project and all its files' in source
