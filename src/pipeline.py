import os

from src.article import get_article, url_to_title, url_to_lang, article_char_count
from src.translate import translate_article, DeepLTranslator
from src.analysis import analyze_articles
from src.render import render_html, render_to_string

# CSS URL path served by the web app (see app.mount("/static", ...)). Used by the
# web entry point; the CLI entry point uses render_html's own relative path instead.
WEB_CSS_HREF = "/static/wikipedia-style.css"

# Size ceiling for the public web path, in translatable characters across BOTH articles.
# Two reasons to cap: DeepL's free tier is 500k characters/month, and the NLI stage
# compares paragraphs pairwise, so runtime grows quadratically with article size.
# 50k clears every committed example (the largest, axolotl ES+EN, is ~45k) while
# rejecting a giant like en:France (~91k on its own). Tune per deploy via the env var;
# the CLI path passes no limit at all, so local runs stay uncapped.
WEB_MAX_CHARS = int(os.environ.get("WIKIMERGE_MAX_CHARS", "50000"))

# function: _build_analysis(config: dict, max_chars: int|None) -> (analysis, lang1, lang2)
# Shared core for both entry points: fetch -> translate -> analyze. Returns the
# analysis plus the two language codes (needed by the renderers). No rendering, no I/O.
# max_chars, when set, rejects oversized pairs AFTER fetching (free, Wikipedia) but
# BEFORE translating (billed, DeepL) -- so an over-limit request costs nothing.
def _build_analysis(config, max_chars=None):
    # parse title and language from url
    title1 = url_to_title(config["url1"])
    lang1 = url_to_lang(config["url1"])
    title2 = url_to_title(config["url2"])
    lang2 = url_to_lang(config["url2"])

    # fetch raw articles
    a1_orig = get_article(lang1, title1)
    a2_orig = get_article(lang2, title2)

    # size gate (web only) -- checked here so we bail before spending any DeepL quota
    if max_chars:
        total = article_char_count(a1_orig) + article_char_count(a2_orig)
        if total > max_chars:
            raise ValueError(
                "That pair is too big for the hosted demo: %d characters of text, "
                "limit %d. Pick a shorter pair, or run the CLI locally where there "
                "is no limit." % (total, max_chars)
            )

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
    analysis, lang1, lang2 = _build_analysis(config, max_chars=WEB_MAX_CHARS)

    # render and return the HTML string; css served at the web static path
    return render_to_string(config["title_out"], analysis, WEB_CSS_HREF, lang1, lang2)
