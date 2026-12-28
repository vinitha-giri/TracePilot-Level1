"""Optional browser regression. Runs an isolated, offline console and saves local screenshots."""

import argparse
import json
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

import service


def exercise(server, browser, out):
    url = f"http://127.0.0.1:{server.server_port}/"
    errors = []

    def page_for(width=1440, height=960):
        page = browser.new_page(
            viewport={"width": width, "height": height}, device_scale_factor=1, accept_downloads=True
        )
        page.on("pageerror", lambda e: (errors.append(e), print("JS ERROR", str(e)[:280])))
        page.set_default_timeout(8500)
        page.goto(url)
        return page

    def capture(page, name, full=False):
        page.screenshot(path=out / (name + ".png"), full_page=full, animations="disabled")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name

    p = page_for()

    def tab(name):
        p.locator(".rv-tabs").get_by_role("button", name=name, exact=True).click()
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")

    def example(name):
        p.select_option("#rv-source", "example/" + name)
        p.wait_for_selector("#review:not([aria-busy]) #rv-reviewer")
        assert p.locator("#rv-source").input_value() == "example/" + name

    def decision(action):
        p.fill("#rv-reviewer", "judge-1")
        if action == "approve":
            assert not p.is_enabled("[data-rv-decision=approve]")
            p.check("#rv-confirm")
        else:
            assert not p.is_enabled("[data-rv-decision=approve]")
        p.click("[data-rv-decision=" + action + "]")
        p.wait_for_selector('#rv-main:has-text("Decision history")')

    def loaded(title):
        p.wait_for_selector('#review h1:has-text("' + title + '")')
        print("opened", title, flush=True)

    p.click("#demo-mode")
    capture(p, "diagnosis")
    p.click("#intro [data-review-source]")
    loaded("Joint contributors")
    assert p.locator(".rv-row[data-candidate]").count() == 5
    p.set_viewport_size({"width": 1440, "height": 1170})
    capture(p, "review")
    p.click("[data-candidate^=restore_filter]")
    assert "85 rows" in p.inner_text("#rv-main")
    for name in ["Risk & impact", "Plan", "Evidence", "Activity", "Compare"]:
        tab(name)
    p.click("[data-candidate^=combined]")
    tab("Risk & impact")
    capture(p, "risk")
    tab("Compare")
    second = page_for()
    second.click("#review-mode")
    second.fill("#rv-reviewer", "second-reviewer")
    decision("approve")
    second.click("[data-rv-decision=reject]")
    second.wait_for_selector('#rv-message:has-text("Review changed or expired")')
    second.click("[data-rv=reload]")
    second.wait_for_selector('.rv-gate:has-text("Approved")')
    second.close()
    assert "3,571 known tokens" in p.inner_text("#rv-main")
    capture(p, "approved")
    for fmt in ("json", "html"):
        with p.expect_download() as result:
            p.click("[data-rv-export=" + fmt + "]")
        raw = result.value.path().read_text(encoding="utf-8")
        assert "judge-1" in raw
        if fmt == "json":
            rec = json.loads(raw)
            assert rec["human_review"]["status"] == "APPROVED"
            assert not rec["safety"]["remediation_executed"]
        else:
            assert "<script" not in raw.lower()
            report = browser.new_page()
            result.value.save_as(out / "example-report.html")
            report.goto((out / "example-report.html").as_uri())
            assert "Approved" in report.inner_text("header")
            report.close()
    tab("Evidence")
    p.click("[data-remove-ref=region-policy]")
    p.wait_for_selector("[data-rv=restore]")
    assert p.is_disabled("[data-rv-decision=approve]")
    tab("Activity")
    assert "Invalidated" in p.inner_text("#rv-main")
    p.click("[data-rv=restore]")
    p.wait_for_selector("#rv-confirm")
    example("unsafe")
    assert "Rejected" in p.inner_text("#rv-main")
    capture(p, "unsafe")
    decision("reject")
    example("pool")
    assert "timeouts" in p.inner_text("#rv-main")
    p.click("[data-candidate^=pool_26]")
    capture(p, "pool")
    for w in (320, 360, 390, 768, 900, 920, 1024, 1280):
        p.set_viewport_size({"width": w, "height": 860})
        for name in ["Risk & impact", "Plan", "Evidence", "Activity", "Compare"]:
            tab(name)
    p.set_viewport_size({"width": 390, "height": 844})
    example("single")
    capture(p, "mobile", True)
    decision("approve")
    example("unknown")
    decision("request_investigation")
    for name in ("false", "changing", "sql"):
        example(name)
        assert p.is_disabled("[data-rv-decision=approve]")
    p.click("#generic-mode")
    p.click("#generic-load")
    p.click("#generic-run")
    p.click("#intake-review")
    loaded("Generic investigation")
    p.click("#telemetry-mode")
    p.select_option("#telemetry-source", "synthetic")
    p.click("#telemetry-run")
    p.click("#intake-review")
    loaded("Telemetry investigation")
    p.set_viewport_size({"width": 1440, "height": 960})
    p.click("#fresh")
    p.select_option("#category", "joint")
    p.click("#start")
    p.click("#inspect-run")
    p.click("#intro [data-review-source]")
    loaded("Manual investigation")
    p.click("#fresh")
    p.select_option("#origin", "file")
    p.set_input_files(
        "#upload",
        {
            "name": "snapshot.json",
            "mimeType": "application/json",
            "buffer": server.files["/samples/filter.json"],
        },
    )
    p.click("#start")
    p.click("#inspect-run")
    p.click("#intro [data-review-source]")
    loaded("Manual investigation")
    assert "External snapshot" in p.text_content(".rv-heading")
    p.click("#live-mode")
    p.click("#configure")
    p.select_option("#speed", "25")
    p.uncheck("#automatic")
    p.click("#restart-sim")
    p.select_option("#fault", "pool")
    p.click("#inject")
    p.locator('[data-review-source^="live/"]').first.click(timeout=25000)
    loaded("Live incident")
    capture(p, "live")
    assert not errors, errors
    print("ALL BROWSER CHECKS PASSED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="Local Chrome or Chromium executable")
    parser.add_argument("--output", type=Path, default=Path("output/browser-review"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with service.Console(0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(
                executable_path=args.chrome,
                headless=True,
                args=["--disable-background-networking", "--disable-sync"],
            )
            try:
                exercise(server, browser, args.output.resolve())
            finally:
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
