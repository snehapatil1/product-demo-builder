"""Opt-in Edge layout smoke test against an isolated Streamlit server.

Set OUTPUT_VISUAL_URL and optionally OUTPUT_VISUAL_SCREENSHOTS before running.
The server should use a disposable DATA_DIR containing a project.
"""
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.getenv("OUTPUT_VISUAL_URL"), reason="isolated visual server not configured")


@pytest.mark.parametrize("width,height", [(1440, 900), (900, 900), (600, 900)])
def test_output_layout_in_edge(width, height):
    from playwright.sync_api import sync_playwright

    edge = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(edge), headless=True)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(os.environ["OUTPUT_VISUAL_URL"], wait_until="domcontentloaded")
        page.get_by_role("heading", name="Output & History").wait_for(timeout=60000)
        page.get_by_text("Select Project", exact=True).wait_for()
        page.wait_for_timeout(1000)
        screenshot_dir = Path(os.environ.get("OUTPUT_VISUAL_SCREENSHOTS", "."))
        screenshot_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot_dir / f"output_{width}.png"), full_page=True)
        assert page.locator('[data-testid="stAppDeployButton"]').is_visible()
        menu = page.get_by_role("button", name="Main menu")
        assert menu.is_visible()
        menu.click()
        assert menu.get_attribute("aria-expanded") == "true"
        menu.click()
        sidebar = page.locator('[data-testid="stSidebar"]')
        if sidebar.get_attribute("data-collapsed") != "true":
            sidebar.hover()
            page.get_by_role("button", name="Collapse sidebar").click()
        page.get_by_role("button", name="Expand sidebar").click()
        assert sidebar.get_attribute("data-collapsed") == "false"
        assert page.get_by_role("heading", name="Output & History").is_visible()
        for label in ("Select Project", "Version", "Export Preset"):
            widget = page.locator('[data-testid="stSelectbox"]').filter(has=page.get_by_text(label, exact=True))
            rect = widget.bounding_box()
            assert rect and rect["x"] >= 0 and rect["x"] + rect["width"] <= width + 1, (label, rect)
        if width <= 900:
            title = page.get_by_role("heading", name="Output & History").bounding_box()
            picker = page.locator('[data-testid="stSelectbox"]').filter(has=page.get_by_text("Select Project", exact=True)).bounding_box()
            assert picker["y"] >= title["y"] + title["height"]
        browser.close()
