"""Review redesign contract, independent of live projects and paid services."""
import ast
from pathlib import Path
import unittest

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '2_Review.py'

class ReviewDesignTests(unittest.TestCase):
    def test_shared_brand_and_three_workflow_panels(self):
        source = PAGE.read_text(encoding='utf-8')
        tree = ast.parse(source)
        calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertTrue({'inject_brand_css', 'render_header', 'render_sidebar_brand', 'page_icon'} <= calls)
        self.assertIn('Refine for audience', source)
        self.assertIn('SCRIPT WORKSPACE', source)
        self.assertNotIn('pdb-hero-icon', source)

if __name__ == '__main__':
    unittest.main()
