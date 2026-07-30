"""Pre-render the featured example merges to static/examples/<slug>.html.

Run once (and again only to refresh) from the repo root:  python -m scripts.gen_examples
Needs DEEPL_API_KEY in .env. The output pages are committed so the deployed demo is
instant and spends no DeepL quota at runtime. The single source of truth for which
pairs to render is EXAMPLES in app.py.
"""
import os
import sys

# make the repo root importable when run as a plain script (python scripts/gen_examples.py)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import EXAMPLES, EXAMPLES_DIR
from src.pipeline import run_pipeline_to_html


def main():
    os.makedirs(EXAMPLES_DIR, exist_ok=True)
    failures = 0
    for e in EXAMPLES:
        print("Generating: " + e["title"])
        config = {"url1": e["url1"], "url2": e["url2"], "title_out": e["title"]}
        try:
            merged_html = run_pipeline_to_html(config)
        except Exception as ex:
            failures += 1
            print("  FAILED: " + str(ex))
            continue
        path = os.path.join(EXAMPLES_DIR, e["slug"] + ".html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(merged_html)
        print("  wrote " + path + " (" + str(len(merged_html)) + " bytes)")
    print("\nDone. " + str(len(EXAMPLES) - failures) + "/" + str(len(EXAMPLES)) + " succeeded.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
