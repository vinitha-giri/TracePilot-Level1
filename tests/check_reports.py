"""Optional QA of locally generated synthetic HTML. Browser mode executes the embedded UI."""
import argparse
import json
from pathlib import Path
import re
import shutil
import os

HERE = Path(__file__).resolve().parents[1]

# Drive the controls, then check the DOM against the independent serialized bundle.
INTERACT = """() => {
  const first = JSON.parse(document.getElementById('data').textContent)
  const all = [first, ...(first.gallery || [])]
  let clicks = 0, context = ''
  const assert = (ok, reason) => { if (!ok) throw Error(context + ' ' + reason) }
  const query = selector => document.querySelector(selector)
  const many = selector => Array.from(document.querySelectorAll(selector))
  const click = selector => {
    const button = query(selector)
    assert(button, 'missing ' + selector)
    button.click()
  }
  const change = (selector, value) => {
    const el = query(selector)
    el.value = value
    el.dispatchEvent(new Event('change', {bubbles:true}))
  }
  const nav = value => click('.navlinks button[data-value="'+value+'"]')
  const close = () => click('dialog[open] [data-act=close]')
  for(const [index,original] of all.entries()){
    if(index) change('#scenario', index)
    const states = [['',original],...Object.entries(original.withdrawals)]
    const headline = query('#summary').textContent
    for(const [key,state] of states) {
      context = (original.title || original.report.alert.target) + ' / ' + key
      const r = state.report
      const records = new Map(r.evidence.map(e => [e.record.id,e.record]))
      for(const rows of Object.values(state.observations||{})){
        for(const record of rows)records.set(record.id,record)
      }
      const citations = () => {
        for(const el of many('main button[data-key]')){
          el.click()
          assert(query('dialog[open] #record')?.textContent ===
            JSON.stringify(records.get(el.dataset.key),null,2), 'citation ' + el.dataset.key)
          clicks++
          close()
        }
      }
      nav('overview')
      click('[data-act=withdraw]')
      assert(many('#options button').length===states.length,'withdrawal options')
      click('#options button[data-value="'+key+'"]')
      assert(query('#options [aria-pressed=true]').dataset.value===key,'selection')
      close()
      assert(query('#verdict').textContent.toLowerCase()===r.verdict.replaceAll('_',' '),'verdict')
      assert(query('#diagnosis').textContent.includes(r.finding.statement),'finding')
      if(r.root_cause)assert(query('#summary').textContent===r.root_cause.statement,'cause')
      assert(!!query('#experiment')===!!state.experiment,'replay')
      assert(many('#grades .rule').length===r.confidence_detail.factors.length+2,'grades')
      assert(many('#diagnosis .rule').length===1+r.chain.length+Number(!!r.root_cause)+Number(!!r.missing.length),'chain')
      if(key==='runs')assert(!query('main').innerText.includes('Linked retry'),'withdrawn retry')
      if(key==='lineage')assert(!query('.node'),'withdrawn topology')
      if(key==='metrics')assert(!query('#grades .rule .teal'),'unsupported incident confidence')
      for(const node of many('.node')){
        node.click()
        assert(query('#modal-title').textContent===node.dataset.value, 'node')
        const entry = query('#node-list .record')
        if(entry){
          entry.click()
          assert(query('#record').textContent===JSON.stringify(records.get(entry.dataset.key),null,2),'node record')
          clicks++
          click('[data-act=back]')
          assert(query('#node-list').dataset.node===node.dataset.value,'node navigation')
        }
        close()
      }
      citations()
      nav('replay')
      const matrices = r.episodes.filter(e=>e.replay).map(e=>e.replay.matrix)
      assert(many('.cell').length===(state.experiment?4:0),'matrix visibility')
      for(const [i,matrix] of matrices.entries()){
        if(i)change('#episode',i)
        assert(many('.cell strong').map(el=>el.textContent.replaceAll(',','')).join()===matrix.flat().join(),'matrix')
        for(const cell of many('.cell')){
          cell.click()
          assert(!query('#cell-note').hidden,'cell explanation')
          citations()
        }
      }
      nav('timeline')
      assert(many('#content article').length===r.episodes.length, 'episode count')
      for(const ep of r.episodes)assert(query('#content').textContent.includes(ep.statement),'episode text')
      citations()
      nav('hypotheses')
      assert(many('#alternatives article').length===r.hypotheses.length+r.alternatives.length,'hypotheses')
      assert(many('#actions article').length===r.actions.length,'read actions')
      assert(many('#actions article .callout').length===state.usage.decisions.length,'decisions')
      citations()
      nav('evidence')
      assert(many('#records .record').length===records.size,'explorer count')
      citations()
      nav('safety')
      assert(query('#content').textContent.includes('Read only'),'safety')
    }
    if(query('[data-act=reset]'))click('[data-act=reset]')
    nav('overview')
    assert(query('#summary').textContent===headline,'restore')
  }
  return clicks
}"""


def validate(bundle, schema=None):
    views = [("Original", bundle), *bundle["withdrawals"].items()]
    for hidden, view in views:
        r = view["report"]
        if schema:
            schema.validate(r)
        assert all(e["source"] != hidden for e in r["evidence"])
        ids = {e["record"]["id"] for e in r["evidence"]}
        assert len(ids) == len(r["evidence"])
        grades = r["confidence_detail"]
        for item in [r["finding"], r["root_cause"], r["diagnosis"], view["experiment"],
                     grades["incident"], grades["root_cause"], *grades["factors"],
                     *r["chain"], *r["episodes"], *r["alternatives"], *r["throughput"]]:
            if item:
                assert set(item["evidence_ids"]) <= ids
                if "replay" in item:
                    assert set(item["replay"]["evidence_ids"]) <= ids
        for h in r["hypotheses"]:
            assert set(h["support"] + h["counterevidence"]) <= ids
        for decision in view["usage"]["decisions"]:
            assert set(decision["revision"]["counterevidence"]) <= ids
            for h in decision["hypotheses"]:
                assert set(h["cited_ids"] + h["counterevidence"]) <= ids
        if hidden != "Original":
            assert not view["usage"]["decisions"] and not view["usage"]["provider_attempts"]
            assert all(a["tool"] != hidden for a in r["actions"])
    return len(views)


def exercise_gallery(page):
    """Check all scenario/section layouts and operate the judge demo like a user."""
    page.set_default_timeout(7000)
    for width in (1366, 1024, 768, 390, 320):
        page.set_viewport_size({"width":width, "height":844})
        errors = page.evaluate("""() => {
          const failures = []
          const items = [...document.querySelectorAll('#scenario option')]
          for(const item of items){
            const select = document.querySelector('#scenario')
            select.value = item.value
            select.dispatchEvent(new Event('change',{bubbles:true}))
            for(const button of [...document.querySelectorAll('.navlinks button')]){
              const tab = button.dataset.value
              document.querySelector('.navlinks [data-value="'+tab+'"]').click()
              if(document.documentElement.scrollWidth>innerWidth)failures.push([item.text,tab,'page'])
              for(const el of document.querySelectorAll('.metric,.panel,button,.callout,.matrix')){
                if(el.clientWidth && el.scrollWidth>el.clientWidth+2)
                  failures.push([item.text,tab,el.className,el.scrollWidth-el.clientWidth])
              }
            }
          }
          return failures
        }""")
        assert not errors, (width, errors[:10])

    page.set_viewport_size({"width":390, "height":844})
    page.select_option("#scenario", label="Changing root causes")
    assert "Initiating" in page.inner_text(".network")
    page.select_option("#graph-time", index=1)
    assert "Sustaining" in page.inner_text(".network")
    page.click('[data-act="expand"]')
    page.locator("#expanded .node").first.press("Enter")
    page.locator("#node-list button").first.click()
    assert page.is_visible("#record")
    page.keyboard.press("Escape")
    page.select_option("#mobile-tab", "timeline")
    page.select_option("#timeline-filter", "all")
    assert page.locator(".event").count() > 2
    page.select_option("#mobile-tab", "evidence")
    page.select_option("#source", "changes")
    page.select_option("#scope", "yes")
    key = page.locator(".record").first.get_attribute("data-key")
    page.fill("#search", key)
    assert page.locator(".record").count() == 1
    page.locator(".record").press("Enter")
    assert json.loads(page.text_content("#record"))["id"] == key
    page.keyboard.press("Escape")
    page.select_option("#scenario", label="False alarm and recovery")
    assert not page.locator(".wires .red").count()
    page.click('[data-act="withdraw"]')
    page.click('#options [data-value="runs"]')
    page.keyboard.press("Escape")
    assert "Recovered" not in page.inner_text("main")
    page.click('.banner button')
    assert "Recovered" in page.inner_text(".network")

    page.set_viewport_size({"width":1366, "height":900})
    page.select_option("#scenario", label="Scripted investigation")
    page.click('.navlinks [data-value="hypotheses"]')
    assert "Previous leader contradicted" in page.inner_text(".journey")
    page.click('[data-act="play"]')
    page.click("#toggle")
    assert page.inner_text("#toggle") == "Play"
    page.click('[data-act="next"]')
    assert "Step 2" in page.text_content("#player-step")
    page.click('[data-act="prev"]')
    page.locator(".jump").last.click()
    assert "Verifier" in page.text_content("#player-step")
    page.click('.player-controls [data-act="jump"]')
    assert "Step 1" in page.text_content("#player-step")
    page.click("#toggle")
    page.locator("#player-step .eyebrow").filter(has_text="Step 2").wait_for()
    page.keyboard.press("Escape")
    assert not page.is_visible("dialog")


def check(files, schema=None, browser=None):
    clicks = views = 0
    for path in files:
        html = path.read_text(encoding="utf8")
        data = json.loads(re.search('<script type="application/json" id="data">(.*?)</script>', html, re.S)[1])
        for case in [data, *data.get("gallery", [])]:
            views += validate(case, schema)
        if browser:
            page = browser.new_page(offline=True, reduced_motion="reduce", viewport={"width":1280, "height":900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda request: errors.append(request.url))
            page.set_content(html)
            clicks += page.evaluate(INTERACT)
            for width in (1280, 768, 390, 320):
                page.set_viewport_size({"width":width, "height":900})
                assert page.evaluate("document.documentElement.scrollWidth") <= width, path
            if data.get("gallery"):
                exercise_gallery(page)
            page.close()
            assert not errors, (path, errors)
    print(len(files), "reports,", views, "views,", clicks, "browser citation clicks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="Generated HTML files or report directories")
    parser.add_argument("--schema", action="store_true", help="Use installed jsonschema")
    parser.add_argument("--browser", action="store_true", help="Use installed Playwright and Chromium")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization so checks are active")
    files = []
    for p in args.files:
        found = sorted(p.glob("*.html")) if p.is_dir() else [p]
        if not found:
            parser.error(f"No generated reports in {p}")
        files.extend(found)
    schema = None
    if args.schema:
        from jsonschema import Draft202012Validator
        definition = json.loads((HERE / "web" / "report.schema.json").read_text(encoding="utf8"))
        Draft202012Validator.check_schema(definition)
        schema = Draft202012Validator(definition)
    if args.browser:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=os.getenv("TRACE_CHROME") or shutil.which("chromium"))
            try:
                check(files, schema, browser)
            finally:
                browser.close()
    else:
        check(files, schema)


if __name__ == "__main__":
    main()
