import os
import html

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from src.pipeline import run_pipeline_to_html

# paths (absolute, so the app works regardless of the process's working directory)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="WikiMerge")

# serve the stylesheet (and any future assets) at /static/... so both the form
# page and the rendered merge output resolve /static/wikipedia-style.css
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# minimal form page. kept inline for the MVP; easy to move to a template later.
FORM_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>WikiMerge</title>
  <link rel="stylesheet" href="/static/wikipedia-style.css">
</head>
<body>
  <main style="max-width: 640px; margin: 2rem auto; padding: 0 1rem;">
    <h1>WikiMerge</h1>
    <p>Merge two Wikipedia articles from different languages into one view,
       showing where the editions agree, contradict each other, and cover
       unique ground.</p>
    <form method="post" action="/merge">
      <p><label>Article URL 1<br>
        <input type="url" name="url1" required style="width:100%"
               placeholder="https://es.wikipedia.org/wiki/..."></label></p>
      <p><label>Article URL 2<br>
        <input type="url" name="url2" required style="width:100%"
               placeholder="https://fr.wikipedia.org/wiki/..."></label></p>
      <p><label>Output title<br>
        <input type="text" name="title_out" required style="width:100%"
               placeholder="Merged Article"></label></p>
      <p><button type="submit">Merge</button></p>
    </form>
    <!-- Phase 2.5: example buttons linking to pre-rendered /static/examples/*.html go here -->
  </main>
</body>
</html>
"""


# friendly error page shown instead of a bare 500 (bad URL, DeepL failure, ...).
# the message is escaped so an exception string can never inject markup.
def _error_page(message):
    safe = html.escape(str(message))
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>WikiMerge - error</title>
  <link rel="stylesheet" href="/static/wikipedia-style.css">
</head>
<body>
  <main style="max-width: 640px; margin: 2rem auto; padding: 0 1rem;">
    <h1>Couldn't build that pair</h1>
    <p>%s</p>
    <p><a href="/">&larr; Try again</a></p>
  </main>
</body>
</html>
""" % safe


@app.get("/", response_class=HTMLResponse)
def index():
    return FORM_PAGE


@app.post("/merge", response_class=HTMLResponse)
def merge(url1: str = Form(...), url2: str = Form(...), title_out: str = Form(...)):
    config = {
        "url1": url1.strip(),
        "url2": url2.strip(),
        "title_out": title_out.strip(),
    }
    try:
        merged_html = run_pipeline_to_html(config)
    except Exception as e:
        # any failure (bad URL, article not found, DeepL error, ...) -> friendly 400
        return HTMLResponse(_error_page(e), status_code=400)
    return HTMLResponse(merged_html)
