import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


class BrandTests(unittest.TestCase):
    def setUp(self):
        self.st = types.ModuleType('streamlit')
        self.st.markdown = MagicMock()
        self.st.sidebar = types.SimpleNamespace(markdown=MagicMock())
        self.modules = patch.dict(sys.modules, {'streamlit': self.st})
        self.modules.start()
        sys.modules.pop('core.ui_brand', None)
        self.brand = importlib.import_module('core.ui_brand')

    def tearDown(self):
        self.modules.stop()
        sys.modules.pop('core.ui_brand', None)

    def test_icon_is_real_png(self):
        path = Path(self.brand.page_icon())
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')

    def test_header_escapes_text_and_centers(self):
        self.brand.render_header('<Title>', 'A & B')
        html = self.st.markdown.call_args.args[0]
        self.assertIn('&lt;Title&gt;', html)
        self.assertIn('A &amp; B', html)
        self.assertIn('demopro-header', html)
        self.assertTrue(self.st.markdown.call_args.kwargs['unsafe_allow_html'])

    def test_css_and_sidebar_render(self):
        self.brand.inject_brand_css()
        css = self.st.markdown.call_args.args[0]
        self.assertIn('text-align: center', css)
        self.brand.render_sidebar_brand()
        html = self.st.sidebar.markdown.call_args.args[0]
        self.assertIn('Demo', html)
        self.assertIn('data:image/png;base64,', html)


if __name__ == '__main__':
    unittest.main()
