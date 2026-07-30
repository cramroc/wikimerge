# tests for src/article.py's parse_blocks: turning a section's HTML extract into ordered
# paragraph/list blocks. Pure HTML parsing -- no network, no models.
from src.article import parse_blocks


def test_plain_paragraph_becomes_a_para_block():
    blocks = parse_blocks("<p>Hello world.</p>")
    assert blocks == [{"kind": "para", "text": "Hello world."}]


def test_multiple_paragraphs_keep_order():
    blocks = parse_blocks("<p>First.</p><p>Second.</p>")
    assert [b["text"] for b in blocks] == ["First.", "Second."]
    assert all(b["kind"] == "para" for b in blocks)


def test_standalone_unordered_list_becomes_a_list_block():
    blocks = parse_blocks("<ul><li>alpha</li><li>beta</li></ul>")
    assert blocks == [{"kind": "list", "ordered": False, "items": ["alpha", "beta"]}]


def test_ordered_list_sets_ordered_true():
    blocks = parse_blocks("<ol><li>one</li><li>two</li></ol>")
    assert blocks[0]["kind"] == "list"
    assert blocks[0]["ordered"] is True
    assert blocks[0]["items"] == ["one", "two"]


def test_colon_intro_list_is_attached_to_its_paragraph():
    # a list directly following a paragraph ending in ":" rides along on that paragraph
    html = "<p>The ingredients are:</p><ul><li>flour</li><li>water</li></ul>"
    blocks = parse_blocks(html)
    assert len(blocks) == 1
    assert blocks[0]["kind"] == "para"
    assert blocks[0]["text"] == "The ingredients are:"
    assert blocks[0]["list"] == {"ordered": False, "items": ["flour", "water"]}


def test_list_not_after_colon_stays_standalone():
    html = "<p>A normal sentence.</p><ul><li>x</li><li>y</li></ul>"
    blocks = parse_blocks(html)
    assert [b["kind"] for b in blocks] == ["para", "list"]
    assert "list" not in blocks[0]  # not attached


def test_reference_superscripts_are_stripped_but_exponents_kept():
    html = '<p>Area is 5 km<sup>2</sup> today<sup class="reference">[1]</sup>.</p>'
    blocks = parse_blocks(html)
    text = blocks[0]["text"]
    assert "[1]" not in text          # citation marker removed
    assert "km2" in text.replace(" ", "")  # exponent preserved


def test_bracketed_ref_without_class_is_stripped():
    html = "<p>Claim<sup>[citation needed]</sup>.</p>"
    assert blocks_text(html) == "Claim."


def test_empty_paragraphs_and_items_are_skipped():
    html = "<p>   </p><p>Real.</p><ul><li></li><li>kept</li></ul>"
    blocks = parse_blocks(html)
    assert [b.get("text") for b in blocks if b["kind"] == "para"] == ["Real."]
    list_block = [b for b in blocks if b["kind"] == "list"][0]
    assert list_block["items"] == ["kept"]


def test_whitespace_is_normalised():
    html = "<p>lots\n\n  of   space</p>"
    assert blocks_text(html) == "lots of space"


def test_empty_html_returns_no_blocks():
    assert parse_blocks("") == []
    assert parse_blocks(None) == []


# small helper for the single-paragraph assertions above
def blocks_text(html):
    blocks = parse_blocks(html)
    return blocks[0]["text"]
