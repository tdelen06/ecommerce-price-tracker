"""Run with a freshly seeded server at 127.0.0.1:8765 and Google Chrome."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path("screenshots")
out.mkdir(exist_ok=True)
with sync_playwright() as runner:
    browser = runner.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto("http://127.0.0.1:" + os.getenv("TRACKER_PORT", "8765") + "/")
    page.locator("#chart svg").wait_for(timeout=10000)
    assert page.locator("#chart circle").count() == 42
    assert page.locator("#rows tr").count() == 8
    assert "$145.00" in page.locator("#sellers").inner_text()
    page.screenshot(path=out / "overview.png", full_page=True)
    page.select_option("#range", "7")
    assert page.locator("#chart circle").count() == 21
    page.select_option("#category", "Displays")
    assert page.locator("#rows tr").count() == 2
    page.fill("#search", "PX-103")
    page.locator("#rows button").click()
    page.get_by_text("No available offers").wait_for(timeout=5000)
    page.click("#logs")
    page.check("#issues")
    assert "invalid price" in page.locator("#activity").inner_text()
    page.uncheck("#issues")
    page.screenshot(path=out / "log.png")
    for kind in ("csv", "xlsx"):
        with page.expect_download() as download:
            page.click(f'a[href="/reports/{kind}"]')
        assert download.value.suggested_filename == "offers." + kind
        assert download.value.path().stat().st_size > 100
    page.click("#overview")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    browser.close()
    print("Chrome checks passed")
