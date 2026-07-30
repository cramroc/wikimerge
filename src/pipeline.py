
from src.article import get_article, url_to_title, url_to_lang
from src.translate import translate_article, DeepLTranslator
from src.analysis import analyze_articles
from src.render import render_html, render_to_string

# CSS URL path served by the web app (see app.mount("/static", ...)). Used by the
# web entry point; the CLI entry point uses render_html's own relative path instead.
WEB_CSS_HREF = "/static/wikipedia-style.css"

# function: _build_analysis(config: dict) -> (analysis, lang1, lang2)
# Shared core for both entry points: fetch -> translate -> analyze. Returns the
# analysis plus the two language codes (needed by the renderers). No rendering, no I/O.
def _build_analysis(config):
    # parse title and language from url
    title1 = url_to_title(config["url1"])
    lang1 = url_to_lang(config["url1"])
    title2 = url_to_title(config["url2"])
    lang2 = url_to_lang(config["url2"])

    # fetch raw articles
    a1_orig = get_article(lang1, title1)
    a2_orig = get_article(lang2, title2)

    # translator
    translator = DeepLTranslator()

    # translate articles
    a1_trans = translate_article(a1_orig, lang1, translator)
    a2_trans = translate_article(a2_orig, lang2, translator)

    # analyse the two articles: per section, what they share vs. what each covers
    # uniquely. this analysis IS the body now (no separate flat merge step)
    analysis = analyze_articles(a1_trans, a2_trans)

    return analysis, lang1, lang2

# function: run_pipeline(config: dict) -> None
def run_pipeline(config):
    """
    CLI entry point: builds the analysis and writes the merged article to disk.

    config keys:
        url1
        url2
        title_out
        outfile (optional)

    Note: outfile is derived from the title via _slugify in main.py. If absent
    or empty, render_html falls back to its default path (output/merged_article.html).
    """
    analysis, lang1, lang2 = _build_analysis(config)

    # render html (outfile derived from title; empty falls back to render's default path)
    render_html(config["title_out"], analysis, config.get("outfile", ""), lang1, lang2)

    # print success message
    print("Wrote merged article to the output/ folder")

    # return nothing
    return None

# function: run_pipeline_to_html(config: dict) -> str
def run_pipeline_to_html(config):
    """
    Web entry point: builds the analysis and returns the merged article as an HTML
    string (no disk write, no printing). Uses the web static-URL for the stylesheet.

    config keys:
        url1
        url2
        title_out
    """
    analysis, lang1, lang2 = _build_analysis(config)

    # render and return the HTML string; css served at the web static path
    return render_to_string(config["title_out"], analysis, WEB_CSS_HREF, lang1, lang2)
