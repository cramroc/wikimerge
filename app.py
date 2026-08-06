import os
import html
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import src.nli as nli
import src.similarity as similarity
from src.pipeline import run_pipeline_to_html

log = logging.getLogger("wikimerge")

# paths (absolute, so the app works regardless of the process's working directory)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
EXAMPLES_DIR = os.path.join(STATIC_DIR, "examples")

# Featured example merges. Single source of truth: the generator (scripts/gen_examples.py)
# writes static/examples/<slug>.html for each entry, and GET / links to them. These pages
# are pre-rendered and committed so the demo is instant and spends no DeepL quota at runtime.
EXAMPLES = [
    {
        "slug": "croissant-fr-de",
        "title": "Croissant (FR + DE)",
        "url1": "https://fr.wikipedia.org/wiki/Croissant_(viennoiserie)",
        "url2": "https://de.wikipedia.org/wiki/Croissant",
    },
    {
        "slug": "axolotl-es-en",
        "title": "Axolotl (ES + EN)",
        "url1": "https://es.wikipedia.org/wiki/Ambystoma_mexicanum",
        "url2": "https://en.wikipedia.org/wiki/Axolotl",
    },
    {
        "slug": "yeast-pl-ar",
        "title": "Saccharomyces cerevisiae (PL + AR)",
        "url1": "https://pl.wikipedia.org/wiki/Saccharomyces_cerevisiae",
        # Arabic title percent-encoded to keep this source file ASCII-safe
        "url2": "https://ar.wikipedia.org/wiki/%D8%B3%D9%83%D9%8A%D8%B1%D8%A7%D8%A1_%D8%AC%D8%B9%D9%88%D9%8A%D8%A9",
    },
]

# Warmup: both models are lazy singletons (src/similarity.py, src/nli.py), so without
# this the first /merge request pays their load cost on top of its own work. The weights
# are baked into the image at build time, so this is a disk read, not a download.
# Deliberately non-fatal: the pre-rendered example pages need no models at all, and the
# site staying up matters more than a warm cache. A failure here just falls back to lazy.
@asynccontextmanager
async def lifespan(app):
    try:
        similarity.get_model()
        nli.get_model()
        log.info("warmup: embedding + NLI models loaded")
    except Exception as e:
        log.warning("warmup failed, falling back to lazy load: %s", e)
    yield


app = FastAPI(title="WikiMerge", lifespan=lifespan)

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
    <!--EXAMPLES-->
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


# build the "example merges" section injected into the form page
def _examples_html():
    if not EXAMPLES:
        return ""
    items = "\n".join(
        '        <li><a href="/static/examples/%s.html">%s</a></li>'
        % (html.escape(e["slug"]), html.escape(e["title"]))
        for e in EXAMPLES
    )
    return (
        '    <h2>Example merges</h2>\n'
        '    <p>Pre-rendered and instant &mdash; no waiting, no API calls:</p>\n'
        '    <ul>\n' + items + '\n    </ul>'
    )


@app.get("/", response_class=HTMLResponse)
def index():
    return FORM_PAGE.replace("<!--EXAMPLES-->", _examples_html())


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
