# imports
import re
import wikipediaapi
from urllib.parse import urlparse, unquote
from bs4 import BeautifulSoup

# --- HTML block parsing -------------------------------------------------------
# Wikipedia's HTML extract renders prose as <p> and lists as <ul>/<ol>/<dl>. We turn a
# section's HTML into an ordered list of "blocks", each either a paragraph or a list, so
# lists survive as real lists downstream instead of collapsing into run-on text.

# strip citation/edit cruft out of a node in place, then return its normalised plain text.
# Reference superscripts ([1], [réf. souhaitée]) and edit links are removed; genuine
# superscripts (e.g. exponents in "km2") are kept.
def _clean_text(node):
    for sup in node.find_all("sup"):
        cls = " ".join(sup.get("class") or [])
        txt = sup.get_text(strip=True)
        if "reference" in cls or "need_ref" in cls or (txt.startswith("[") and txt.endswith("]")):
            sup.decompose()
    for style in node.find_all("style"):
        style.decompose()
    for ed in node.select("span.mw-editsection"):
        ed.decompose()
    # collapse all runs of whitespace to single spaces
    text = " ".join(node.get_text(" ", strip=True).split())
    # a removed inline ref can leave a stray space before punctuation ("word [1]." -> "word .");
    # tidy spaces before closing punctuation and just inside brackets
    text = re.sub(r"\s+([.,;:!?%)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    return text

# pull the non-empty items out of a <ul>/<ol>/<dl> (direct children only)
def _list_items(el):
    tag = "dd" if el.name == "dl" else "li"
    names = ["dt", "dd"] if el.name == "dl" else ["li"]
    items = []
    for it in el.find_all(names, recursive=False):
        t = _clean_text(it)
        if t:
            items.append(t)
    return items

# parse_blocks(html) -> list[dict]
# Each block is {"kind": "para", "text": ...} or {"kind": "list", "ordered": bool, "items": [...]}.
# A list that directly follows a paragraph ending in ":" is ATTACHED to that paragraph
# (as para["list"]) so an introduced list stays with its intro through the pipeline.
def parse_blocks(html):
    soup = BeautifulSoup(html or "", "html.parser")
    blocks = []
    for el in soup.find_all(["p", "ul", "ol", "dl"], recursive=False):
        if el.name == "p":
            text = _clean_text(el)
            if text:
                blocks.append({"kind": "para", "text": text})
        else:  # ul / ol / dl
            items = _list_items(el)
            if not items:
                continue
            ordered = (el.name == "ol")
            prev = blocks[-1] if blocks else None
            # attach to a preceding colon-introduced paragraph, else stand alone
            if (prev and prev.get("kind") == "para" and not prev.get("list")
                    and prev["text"].rstrip().endswith(":")):
                prev["list"] = {"ordered": ordered, "items": items}
            else:
                blocks.append({"kind": "list", "ordered": ordered, "items": items})
    return blocks

# function: article_char_count(article: dict) -> int
# Total characters of translatable text in a fetched article: paragraph prose, the items
# of a list attached to a paragraph, and standalone list items. This is what a translation
# run would actually be billed for, so it is the honest number to size-check against.
def article_char_count(article):
    total = 0
    for blocks in article.values():
        for b in blocks:
            if b.get("kind") == "para":
                total += len(b.get("text", ""))
                attached = b.get("list")
                if attached:
                    total += sum(len(i) for i in attached.get("items", []))
            else:  # list block
                total += sum(len(i) for i in b.get("items", []))
    return total

# function: url_check(url: str) -> None
def url_check(url):
    # check url is a string and looks like url
    if not isinstance(url, str) or "://" not in url:
        raise ValueError("Expected a full Wikipedia article URL: http(s)://...")

    # parse url
    p = urlparse(url)

    # make checks on parsed url
    ## scheme must be http(s)
    if p.scheme not in ("http", "https"):
        raise ValueError("Scheme must be http or https")
    ## host must be "wikipedia.org" or a subdomain (dot-boundary check, so "evilwikipedia.org" is rejected; p.hostname strips any port and lowercases)
    host = p.hostname
    if host != "wikipedia.org" and not (host or "").endswith(".wikipedia.org"):
        raise ValueError("Host must be wikipedia.org or a subdomain")
    ## path must begin with "/wiki/"
    if not p.path.startswith("/wiki/"):
        raise ValueError("Path must begin with /wiki/")

# function: url_to_title(url: str) -> str
def url_to_title(url):
    # check url is valid
    url_check(url)

    # parse url
    p = urlparse(url)

    # acquire title from url
    ## handle trailing "/" and split segments by "/" (ignoring first empty segment)
    path = p.path.rstrip("/")
    segments = [seg for seg in path.split("/") if seg]
    ## check there is a title segment
    if len(segments) < 2:
        raise ValueError("URL does not contain an article title")
    ## unquote the title segment (last segment)
    title = unquote(segments[-1])
    ## replace "_" with whitespaces and strip
    title = title.replace("_", " ")
    ## return title
    return title

# function: url_to_lang(url: str) -> str 
def url_to_lang(url):
    # check url is valid
    url_check(url)

    # parse url
    parsed_url = urlparse(url)
    
    # edge cases
    if parsed_url.netloc.startswith("www."):
        raise ValueError("URL should not contain 'www.' prefix")
    elif parsed_url.netloc.count('.') < 2:
        raise ValueError("URL does not contain a valid subdomain for language code")
    # return the first part of the netloc (subdomain) as the language code
    lang_code = parsed_url.netloc.split('.')[0]
    return lang_code.lower() # return in lowercase for for wikipedia-api

# function: get_article(lang: str, title: str) -> dict[str, list[dict]]  (each dict: {"heading", "text"})
def get_article(lang, title):
    # instantiate wikipedia api (HTML extract so lists/paragraphs keep their structure)
    wiki = wikipediaapi.Wikipedia(user_agent="Wikimerge/0.1 (https://github.com/cramroc/wikimerge)",
                                  language=lang,
                                  extract_format=wikipediaapi.ExtractFormat.HTML)

    # define page & make sure it exists
    title = title.strip()
    page = wiki.page(title)
    if not page.exists():
        raise ValueError("Article not found: " + title)

    # helper function: collect_blocks(section, heading=None) -> list[dict]
    # Gather a section's own blocks (paragraphs/lists) AND all its subsections' (flattened, in reading order).
    # Each block is tagged with the subsection heading it came from (None for the section's own prose).
    # The headings can still be shown as a label later, even though the subsections themselves are flattened away
    def collect_blocks(section, heading=None):
        # this section's own blocks first, tagged with the heading it's nested under (if any)
        blocks = parse_blocks(section.text)
        for b in blocks:
            b["heading"] = heading
        # then recurse into each subsection (any depth), tagging its blocks with ITS OWN title (deepest subsection wins if nested further, which is the most specific label)
        for sub in section.sections:
            blocks.extend(collect_blocks(sub, heading=sub.title))
        return blocks

    # build result dictionary
    ## initiate dict
    out = {}
    ## introduction (no subsections to tag, so no headings)
    lead_blocks = parse_blocks(page.summary)
    for b in lead_blocks:
        b["heading"] = None
    if lead_blocks:
        out["Lead"] = lead_blocks
    ## sections (each top-level section flattens in all of its subsection blocks, each tagged with the subsection it came from, if any)
    for s in page.sections:
        section_blocks = collect_blocks(s)
        if section_blocks:
            out[s.title] = section_blocks

    # return result dictionary: section title -> list of block records
    # (para: {"kind","heading","text",[list]}; list: {"kind","heading","ordered","items"})
    return out

# test
if __name__ == "__main__":
    test_url = "https://es.wikipedia.org/wiki/Inteligencia_artificial"
    try:
        title = url_to_title(test_url)
        data = get_article("es", title)
    except Exception as e:
        print("Error", e)
    else:
        print("Lang: es")
        print("Title: " + title)
        lead = data.get("Lead", [])
        print("\nLead (first 2 paragraphs):")
        for p in lead[:2]:
            print("-", p["text"], "\n")

        print("Section names:")
        print(list(data.keys()))

        # find a section that actually has subsection-tagged paragraphs, to sanity
        # check the heading is being carried through
        for title, paragraphs in data.items():
            tagged = [p for p in paragraphs if p["heading"]]
            if tagged:
                print("\nExample subsection-tagged paragraph in '" + title + "':")
                print("  heading: " + tagged[0]["heading"])
                print("  text: " + tagged[0]["text"][:120])
                break