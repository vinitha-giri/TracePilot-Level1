"""Optional Playwright walkthrough of the real loopback console with synthetic data only."""
import json
from pathlib import Path
import shutil
import os
import threading

from service import Console

OUT = Path(__file__).resolve().parents[1] / "output" / "live-review"


def exercise(browser, url):
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: None if req.url.startswith(url) else errors.append(req.url))

    def capture(name, width=1380, height=1000, section=None):
        page.set_viewport_size({"width": width, "height": height})
        failures = page.evaluate("""() => {
          const failures = []
          if(document.documentElement.scrollWidth>innerWidth)failures.push('page')
          for(const el of document.querySelectorAll('.metric,.panel,button,.matrix,#stream,.item')){
            if(el.clientWidth && el.scrollWidth>el.clientWidth+2)failures.push(el.id||el.className)
          }
          return failures
        }""")
        assert not failures, (name, failures)
        if section:
            page.locator(section).scroll_into_view_if_needed()
        page.screenshot(path=OUT / (name+".png"))

    def download(selector, destination):
        with page.expect_download() as pending:
            page.click(selector)
        pending.value.save_as(OUT / destination)
        return (OUT / destination).read_bytes()

    def start():
        page.click("#start")
        page.wait_for_selector("#inspect-run")
        assert page.is_visible('#stream [data-stage="diagnosis"]')

    page.goto(url)
    assert not page.is_visible("#model-opt")
    capture("start", 1380, 850)
    capture("mobile", 390, 900)
    page.select_option("#category", "joint")
    page.click('#budget [value="4"]')
    start()
    assert "4 / 4 reads" in page.inner_text("#account")
    capture("log-mobile", 390, 860, "#log-panel")
    capture("log", section="#log-panel")
    page.click("#inspect-run")
    capture("overview", height=1100)
    page.locator(".node").first.press("Enter")
    page.locator("#node-list button").first.click()
    assert page.is_visible("#record")
    page.keyboard.press("Escape")
    page.click('.navlinks [data-value="replay"]')
    assert page.locator(".cell").count() == 4
    capture("replay", height=1100)
    page.click('[data-act="withdraw"]')
    page.click('#options [data-value="changes"]')
    page.keyboard.press("Escape")
    assert not page.is_visible("#downloads") and not page.is_visible("#history")
    assert not page.locator(".cell").count()
    page.click(".banner button")
    data = json.loads(download("#save-json", "joint.json"))
    assert type(data["usage"]["simulation_seed"]) is int
    standalone = download("#save-html", "joint.html").decode()
    assert "connect-src 'none'" in standalone and 'id="session"' not in standalone
    report = browser.new_page(offline=True)
    report.on("pageerror", lambda exc: errors.append(str(exc)))
    report.on("request", lambda req: errors.append(req.url))
    report.set_content(standalone)
    assert json.loads(report.text_content("#data")) == data
    assert report.locator(".node").count()
    report.close()
    page.click('.navlinks [data-value="safety"]')
    assert data["run_id"] in page.inner_text("main")
    page.click("#history")
    assert data["run_id"] in page.inner_text("#run-id")
    page.click("#demo-mode")
    assert page.locator("#scenario option").count() == 11
    page.select_option("#scenario", label="Scripted investigation")
    assert "Scripted planner" in page.inner_text("main")
    page.click("#fresh")
    page.select_option("#origin", "file")
    snapshot = download('#samples a[href$="unknown.json"]', "unknown.json")
    page.set_input_files("#upload", {"name": "invalid.json", "mimeType": "application/json", "buffer": b"{}"})
    page.click("#start")
    page.wait_for_selector("#problem")
    assert not page.is_visible("#inspect-run")
    page.set_input_files("#upload", {"name": "unknown.json", "mimeType": "application/json", "buffer": snapshot})
    capture("snapshot", 820, 1120)
    start()
    page.click("#inspect-run")
    assert "External JSON snapshot" in page.inner_text("#tools")
    assert data["report"]["alert"]["target"] not in page.inner_text("main")
    assert not page.is_visible("#experiment")
    other = json.loads(download("#save-json", "unknown-result.json"))
    assert other["run_id"] != data["run_id"] and other["report"]["missing"]
    assert not other["report"]["diagnosis"]["causes"]
    page.click("#again")
    page.select_option("#origin", "lab")
    page.select_option("#category", "changing")
    capture("small", 320, 850)
    start()
    page.click("#inspect-run")
    assert "Initiating" in page.inner_text(".network")
    page.select_option("#graph-time", index=1)
    assert "Sustaining" in page.inner_text(".network")
    capture("mobile-report", 390, 1000)
    page.close()
    assert not errors, errors
    print("Loopback walkthrough passed. Joint replay", data["experiment"]["matrix"], "· artifacts", OUT)


def main():
    from playwright.sync_api import sync_playwright
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    OUT.mkdir(parents=True, exist_ok=True)
    with Console(0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(headless=True, executable_path=os.getenv("TRACE_CHROME") or shutil.which("chromium"))
            try:
                exercise(browser, f"http://127.0.0.1:{server.server_port}/")
            finally:
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
