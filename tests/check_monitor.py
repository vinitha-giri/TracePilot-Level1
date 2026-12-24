"""Optional Chromium walkthrough of the running synthetic monitor. No provider environment needed."""
import json
from pathlib import Path
import shutil
import os
import threading
from time import perf_counter

from service import Console

OUT = Path(__file__).resolve().parents[1] / "output" / "monitor-review"


def exercise(browser, url):
    page = browser.new_page(reduced_motion="reduce", viewport=dict(width=1440, height=1080))
    page.set_default_timeout(10000)
    errors = []

    def observe(tab):
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("request", lambda req: None if req.url.startswith(url) else errors.append(req.url))

    def capture(name, width=1440, height=1080, scroll="#monitoring", tab=page):
        tab.set_viewport_size(dict(width=width, height=height))
        if scroll == "#monitoring":
            tab.evaluate("window.scrollTo(0,0)")
        else:
            tab.locator(scroll).evaluate("e=>e.scrollIntoView({block:'center'})")
        failures = tab.evaluate("""() => {
          const bad = []
          if(document.documentElement.scrollWidth > innerWidth)bad.push('page')
          for(const el of document.querySelectorAll('.panel,.telemetry,.machine,button,.metric')){
            if(el.clientWidth && el.scrollWidth > el.clientWidth + 2)bad.push(el.id||el.className)
          }
          return bad
        }""")
        assert not failures, (name, failures)
        tab.screenshot(path=OUT / (name+".png"))

    def reset(speed):
        page.click("#configure")
        page.select_option("#speed", speed)
        page.fill("#sim-seed", "17")
        page.uncheck("#automatic")
        page.click("#restart-sim")
        page.wait_for_selector(f'#monitor-clock:has-text("{speed}×")')
        page.wait_for_selector('#live-health :text-is("Healthy")', timeout=14000)

    observe(page)
    page.goto(url)
    page.click("#live-mode")
    page.wait_for_selector(".machine")
    reset("5")
    page.wait_for_selector('#chart-pool:has-text("Median")')
    assert page.locator(".machine").count() == 11
    page.click("#chart-cpu")
    assert "healthy samples" in page.inner_text("#modal")
    page.keyboard.press("Escape")
    capture("healthy")
    page.select_option("#fault", "pool")
    start = perf_counter()
    page.click("#inject")
    page.wait_for_selector('#live-network [data-machine="warehouse"].red')
    page.wait_for_selector('#alert-list:has-text("breaches")')
    capture("detecting")
    page.wait_for_selector("#alert-list .report-link")
    elapsed = perf_counter()-start
    assert "Pool exhaustion" in page.inner_text("#alert-list")
    capture("incident")
    page.click('#live-network [data-machine="warehouse"]')
    assert "Leased" in page.inner_text("#modal")
    page.keyboard.press("Escape")
    page.click("#alert-list summary")
    assert "Verification" in page.inner_text("#alert-list")
    page.click("#alert-list summary")
    capture("mobile", 390, 1000)
    capture("mobile-map", 390, 960, "#live-map")
    capture("tablet", 820, 1140)
    capture("small", 320, 900, "#live-alerts")
    page.set_viewport_size(dict(width=1440, height=1080))
    with page.expect_popup() as popup:
        page.click("#alert-list .report-link")
    report = popup.value
    observe(report)
    report.wait_for_selector("#summary")
    assert "leases" in report.inner_text("#summary")
    capture("report", scroll="header", tab=report)
    report.click('[data-act="withdraw"]')
    report.click('#options [data-value="resources"]')
    report.keyboard.press("Escape")
    assert "leases" not in report.inner_text("main")
    report.click(".banner button")
    report.click('.navlinks [data-value="safety"]')
    assert "Execution log" in report.inner_text("main")
    report.close()
    page.wait_for_selector("#live-archive .report-link", timeout=23000)
    assert not page.locator("#alert-list .report-link").count()
    assert page.locator("#live-archive .report-link").count() == 1
    page.wait_for_selector('#live-health :text-is("Healthy")')
    capture("recovery", scroll="#live-archive")
    with page.expect_download() as result:
        page.click("#live-archive summary")
        page.locator("#live-archive a[download]").click()
    result.value.save_as(OUT / "pool.json")
    bundle = json.loads((OUT / "pool.json").read_bytes())
    assert bundle["usage"]["provider_attempts"] == 0
    assert bundle["usage"]["simulation_seed"] == 17
    assert bundle["report"]["diagnosis"]["causes"] == ["pool_exhaustion"]
    reset("25")
    assert not page.locator("#live-archive .report-link").count()
    page.select_option("#fault", "dual")
    page.click("#inject")
    page.locator("#alert-list .report-link").nth(1).wait_for()
    assert page.locator("#alert-list .report-link").count() == 2
    capture("concurrent")
    page.click("#demo-mode")
    assert page.locator("#scenario option").count() == 11
    capture("gallery")
    page.click("#fresh")
    assert page.is_visible("#start") and not page.is_visible("#monitoring")
    page.close()
    assert not errors, errors
    print(f"Live walkthrough passed. 5× pool command to visible report {elapsed:.2f} s. Artifacts {OUT}")


def main():
    from playwright.sync_api import sync_playwright
    if not __debug__:
        raise RuntimeError("Enable assertions")
    OUT.mkdir(exist_ok=True, parents=True)
    with Console(0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(executable_path=os.getenv("TRACE_CHROME") or shutil.which("chromium"), headless=True)
            try:
                exercise(browser, f"http://127.0.0.1:{server.server_port}/")
            finally:
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
