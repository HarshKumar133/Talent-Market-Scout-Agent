"""Exercise the built UI without any external network access."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("SCOUT_URL", "http://127.0.0.1:8000")
Path("shots").mkdir(exist_ok=True)
with sync_playwright() as driver:
    browser = driver.chromium.launch(
        channel=os.getenv("CHROME_CHANNEL") or None, headless=True
    )
    for width, height, dpr, name in [
        (1440, 900, 2, "desktop-1440x900"),
        (1440, 900, 1, "full-page-1440"),
        (390, 844, 1, "mobile-390x844"),
    ]:
        errors = []
        page = browser.new_page(
            viewport={"width": width, "height": height}, device_scale_factor=dpr
        )

        def restrict(route, errors=errors):
            if route.request.url.startswith(URL + "/"):
                return route.continue_()
            errors.append(route.request.url)
            route.abort()

        page.route("**/*", restrict)
        page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
        page.goto(URL, wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.add_style_tag(content=":root{scroll-behavior:auto}")
        expect(page.locator(".inspector")).to_contain_text("Bangalore", timeout=3000)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(
            path=f"shots/{name}.png",
            full_page=name.startswith("full"),
            animations="disabled",
        )
        if dpr == 1:
            # The saved Adzuna samples exercise both sides of the pay gate.
            page.locator("aside [data-tab=Runs]").click()
            snapshots = page.locator(".runrow").filter(has_text="Adzuna")
            expect(snapshots).to_have_count(2)
            snapshots.filter(has_text="Bangalore").click()
            expect(page.locator("#chart")).to_be_hidden()
            expect(page.locator("#caption")).to_contain_text("Pay withheld")
            page.locator("aside [data-tab=Analytics]").click()
            expect(page.locator(".panel")).to_contain_text("Matching titles")
            expect(page.locator(".panel")).to_contain_text("at least 10 comparable ads")
            page.locator("aside [data-tab=Runs]").click()
            snapshots.filter(has_text="Texas").click()
            expect(page.locator("#chart")).to_be_visible()
            expect(page.locator("output")).to_contain_text("USD 169,050")
            page.locator("aside [data-tab=Builder]").click()
            page.locator('[data-zoom="+"]').click()
            expect(page.locator(".zoom")).to_contain_text("110%")
            page.locator('[data-zoom="fit"]').click()
            page.locator('[data-node="2"]').click()
            expect(page.locator(".inspector")).to_contain_text("plan_search")
            page.locator("#demo").click()
            page.locator('[name="role"]').fill("Software Engineer", timeout=4000)
            page.locator('[name="location"]').fill("Austin, Texas")
            page.locator("#resume .primary").click()
            page.locator('[name="target_postings"]').fill("90", timeout=4000)
            page.locator("#resume .primary").click()
            expect(page.locator(".panel")).to_contain_text("Software Engineer")
            with page.expect_download() as download:
                page.locator("[data-download=json]").click()
            assert "Austin" in json.loads(download.value.path().read_text())["summary"]
            page.locator("aside [data-tab=Analytics]").click()
            expect(page.locator(".panel")).to_contain_text("85 disclosed pay (74.56%)")
            page.locator("aside [data-tab=Memory]").click()
            page.locator("[name=currency]").select_option("GBP")
            page.locator("#memory button").click()
            expect(page.locator("#notice")).to_contain_text("saved")
            page.locator("aside [data-tab=Settings]").click()
            page.locator("[name=approval]").uncheck()
            page.locator("#settings button").click()
            page.locator("#query").fill("Data Analyst, Bangalore")
            page.locator("#run [value=demo]").click()
            expect(page.locator(".panel")).to_contain_text("GBP")
            page.locator('[data-volume="0"]').click()
            expect(page.locator("#step")).to_contain_text("1/2")
            page.locator('[data-route="0"]').click()
            expect(page.locator("#example")).to_contain_text("Bangalore")
            page.locator("#chart").press("ArrowRight")
            expect(page.locator("output")).to_contain_text("P75")
            page.locator("#chart").click(position={"x": 2, "y": 40})
            expect(page.locator("output")).to_contain_text("P10")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors, errors
        print(name, "OK")
        page.close()
    browser.close()
