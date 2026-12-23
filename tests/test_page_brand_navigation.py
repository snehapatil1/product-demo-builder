"""Verify the shared page shell against native Streamlit navigation."""
from urllib.parse import urlsplit

from test_setup_responsive_visual import server, sync_playwright
import os


def test_native_workflow_navigation_and_title_sizes(server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get('SETUP_BROWSER_CHANNEL', 'chrome'), args=['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.route('**/*', lambda route: route.continue_() if urlsplit(route.request.url).hostname == '127.0.0.1' else route.abort())
        page.goto(server)
        for route, title in [('Setup', 'Create Your Demo'), ('Review', 'Review & Build'), ('Output', 'Your Demo Library'), ('Setup', 'Create Your Demo')]:
            page.set_viewport_size({'width': 1440, 'height': 900})
            nav = page.locator('[data-testid="stSidebarNav"]')
            nav.get_by_role('link', name=route, exact=True).click()
            h1 = page.get_by_role('heading', name=title, exact=True)
            h1.wait_for()
            active = nav.locator('[aria-current="page"]')
            assert active.inner_text() == route
            assert active.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(22, 107, 234)'
            page.locator('.demopro-brand').wait_for(state='attached')
            page.locator('.demopro-brand').wait_for()
            assert page.locator('.demopro-brand').count() == 1
            for width, size in [(1440, '36px'), (720, '25px')]:
                page.set_viewport_size({'width': width, 'height': 900})
                assert h1.evaluate('el => getComputedStyle(el).fontSize') == size
                assert h1.evaluate('el => getComputedStyle(el).textAlign') == 'center'
        browser.close()
