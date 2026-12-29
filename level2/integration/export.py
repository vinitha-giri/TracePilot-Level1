"""Self-contained, printable approval report. All dynamic text is inert."""

from html import escape

from level2.approval.approval_package import render_markdown


def render_html(package):
    title = escape(package["title"])
    status = escape(package["human_review"]["status"].replace("_", " ").title())
    body = []
    for line in render_markdown(package).splitlines():
        tag, content = "p", line
        for prefix, element in (
            ("### ", "h3"),
            ("## ", "h2"),
            ("# ", "small"),
            ("> ", "aside"),
            ("- ", "div"),
        ):
            if line.startswith(prefix):
                tag, content = element, line[len(prefix) :]
                break
        if content:
            body.append(f"<{tag}>{escape(content)}</{tag}>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>TracePilot · {title}</title>
<style>
body{{font:15px/1.6 system-ui,sans-serif;color:#1b2939;margin:4vw auto;max-width:860px;padding:0 4vw;overflow-wrap:anywhere}}
header{{font-weight:700;letter-spacing:.06em;color:#107060}} h1{{margin:.25em 0}}
h2{{border-top:2px solid #244f60;margin-top:1.5em;padding-top:.6em;font-size:20px;break-after:avoid}}
h3{{font-size:16px;color:#107060;margin-bottom:4px;break-after:avoid}} aside{{background:#e4f6f0;padding:16px;margin:22px 0}}
div{{padding:.35em 0;border-bottom:1px solid #e0e6ec;break-inside:avoid}}small{{color:#536373}}
</style><header>TRACEPILOT &nbsp; / &nbsp; ADVISORY REVIEW &nbsp; · &nbsp; {status}</header>
<h1>{title}</h1>{"".join(body)}</html>"""
