"""The page and the PDF come from one renderer (spec 0039 #5.3); plus selectors and mail."""

import datetime
from collections import Counter

import pytest

from apps.api.errors import BusinessError
from apps.orders import rendering, selectors
from apps.orders.models import Order
from apps.orders.services import drafting, lifecycle, notifications, signing

from .factories import TODAY

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("dirty", "clean"),
    [
        ("<p onclick='x'>a</p>", "<p>a</p>"),
        ("<script>alert(1)</script><p>b</p>", "<p>b</p>"),
        ("<p>c<br>d</p>", "<p>c<br>d</p>"),
        ('<ol type="a"><li>x</li></ol>', '<ol type="a"><li>x</li></ol>'),
        ('<ol type="z"><li>x</li></ol>', "<ol><li>x</li></ol>"),
        (
            '<table><tr><td colspan="2" style="x">t</td></tr></table>',
            '<table><tbody><tr><td colspan="2">t</td></tr></tbody></table>',
        ),
        ('<td colspan="99999">z</td>', "z"),
        ("<img src=x onerror=1><p>d</p>", "<p>d</p>"),
        ('<a href="javascript:1">e</a>', "e"),
        ("<h1>h</h1><div>f</div>", "h<p>f</p>"),
    ],
)
def test_sanitising_keeps_only_the_allow_list(dirty, clean):
    assert rendering.sanitize_html(dirty) == clean


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        # Chromium and WebKit: a div per new line, b and i from execCommand (``ORD-13``).
        (
            "<div>Heard.</div><div><b>Bail</b> granted.</div><div><br></div><div>Next</div>",
            "<p>Heard.</p><p><strong>Bail</strong> granted.</p><p><br></p><p>Next</p>",
        ),
        # The first line typed is bare text; each later one is a div.
        ("Heard.<div>Second</div>", "Heard.<p>Second</p>"),
        ("<I>x</I> <B>y</B>", "<em>x</em> <strong>y</strong>"),
        ('<div class="x" style="y">a</div> tail', "<p>a</p> tail"),
        ("<div><div><div>deep</div></div></div>", "<p>deep</p>"),
        # A div holding blocks: its loose lines become paragraphs between them.
        (
            "x<div>a<div>b</div>c <i>d</i><ol><li>e</li></ol>f</div>g",
            "x<p>a</p><p>b</p><p>c <em>d</em></p><ol><li>e</li></ol><p>f</p><p>g</p>",
        ),
        (
            "<ol><li><div>one</div><div>two</div></li></ol>",
            "<ol><li><p>one</p><p>two</p></li></ol>",
        ),
        (
            "<table><tr><td><div>a</div><div><b>b</b></div></td></tr></table>",
            "<table><tbody><tr><td><p>a</p><p><strong>b</strong></p></td></tr></tbody></table>",
        ),
        ("&lt;div&gt; &amp; <div>x &lt;b&gt;</div>", "&lt;div&gt; &amp; <p>x &lt;b&gt;</p>"),
        ("<div><script>alert(1)</script>ok</div>", "<p>ok</p>"),
    ],
)
def test_the_editors_own_markup_is_kept_as_the_allow_list_names_it(typed, kept):
    clean = rendering.sanitize_html(typed)
    assert clean == kept
    assert rendering.sanitize_html(clean) == clean


def test_rewriting_the_editors_markup_takes_linear_time():
    """Many sibling divs once cost quadratic time: one request could hold a worker for a minute."""
    import time

    start = time.monotonic()
    rendering.normalise_editor_markup("<div><p>x</p></div>" * 50_000)
    assert time.monotonic() - start < 5


def test_editor_markup_nested_past_the_parsers_limit_keeps_its_words():
    """Past lxml's depth limit the tree loses text; the rewrite steps aside rather than empty it."""
    assert "SECRET" in rendering.sanitize_html("<b>" * 3000 + "SECRET" + "</b>" * 3000)


def test_an_editors_lines_stay_apart_and_bold_in_the_pdf():
    clean = rendering.sanitize_html("<div>Heard.</div><div><b>Bail</b> granted.</div>")
    assert [block["text"] for block in rendering.html_to_blocks(clean)] == [
        "Heard.",
        "<b>Bail</b> granted.",
    ]


@pytest.mark.parametrize(
    "body",
    [
        '<ol><li>Pay:<ol type="a"><li>A</li><li>B</li></ol></li></ol>',
        "<ul><li>x<ul><li>y</li></ul></li></ul>",
        "<ol><li>x<table><tr><td>y</td></tr></table></li></ol>",
        "<table><tr><td><ol><li>x</li></ol></td></tr></table>",
        # The PDF reads only a list's items and a table's rows: anything else would be lost.
        "<ul><ul><li>x</li></ul></ul>",
        "<ul>loose<li>a</li></ul>",
        "<ol><p>para</p><li>a</li></ol>",
        "<table><caption>c</caption><tr><td>1</td></tr></table>",
        "<strong><ul><li>x</li></ul></strong>",
        # An item outside a list would print as plain text run into its neighbours.
        "<li>Pay 100</li><li>Pay 200</li>",
        "<p>Pay:</p><li>100</li>",
        "<table><tr><td><li>x</li></td></tr></table>",
    ],
)
def test_structure_the_pdf_cannot_draw_is_refused(body):
    with pytest.raises(BusinessError) as excinfo:
        rendering.sanitize_html(body)
    assert excinfo.value.error.code == "E14027"


@pytest.mark.parametrize(
    "body",
    [
        "<ol><li>a</li></ol><ul><li>b</li></ul>",
        "<table><tr><td>A</td><td>B</td></tr><tr><td>C</td><td>D</td></tr></table>",
        '<table><tr><td colspan="2">A</td></tr></table>',
        '<table><tr><td rowspan="2">A</td><td>B</td></tr><tr><td>C</td></tr></table>',
    ],
)
def test_ordinary_lists_and_rectangular_tables_are_accepted(body):
    assert rendering.sanitize_html(body)


def _table(widths):
    return "<table>" + "".join("<tr>" + "<td>x</td>" * w + "</tr>" for w in widths) + "</table>"


@pytest.mark.parametrize(
    "body",
    [
        # One wide row pads every other row to its width: 20 x 501 cells in the PDF.
        _table([20] + [1] * 500),
        # The cap counts every table in the text together.
        _table([20] + [1] * 19) * 26,
    ],
)
def test_tables_that_would_draw_too_many_cells_are_refused(body):
    with pytest.raises(BusinessError) as excinfo:
        rendering.sanitize_html(body)
    assert excinfo.value.error.code == "E14027"
    assert excinfo.value.detail["text"][0].code == "E14027"


def test_a_table_of_as_many_cells_as_the_cap_is_accepted_and_prints():
    assert rendering.MAX_TABLE_CELLS == rendering.MAX_TABLE_COLUMNS * 500
    clean = rendering.sanitize_html(_table([rendering.MAX_TABLE_COLUMNS] * 500))
    # Words, not lines: pypdf 7 extracts a row's cells on one line, earlier ones apart.
    printed = [word for line in _pdf_lines(clean) for word in line.split()]
    assert printed.count("x") == rendering.MAX_TABLE_CELLS


def _pdf_lines(clean):
    """Render sanitised text as the signed PDF draws it; return its text, line by line."""
    pypdf = pytest.importorskip("pypdf")
    import io

    from apps.pdf.renderer import get_renderer

    document = {
        "page": {"size": "A4", "margins": {"bottom": rendering.BOTTOM_MARGIN}},
        "sections": [rendering.html_to_blocks(clean)],
    }
    pdf = get_renderer().render(document, {})
    pages = pypdf.PdfReader(io.BytesIO(pdf)).pages
    return [line.strip() for page in pages for line in page.extract_text().splitlines()]


def _lines(count, per_line="w"):
    return "<br>".join([per_line] * count)


@pytest.mark.parametrize(
    "body",
    [
        # Wider than the page can split into columns that hold a letter.
        "<table><tr>" + "<td>x</td>" * (rendering.MAX_TABLE_COLUMNS + 1) + "</tr></table>",
        # Laid out whole by the PDF, in time that grows with the square of their lines.
        f"<p>{_lines(rendering.MAX_BLOCK_LINES + 1)}</p>",
        _lines(rendering.MAX_BLOCK_LINES + 1),
        f"<ol><li>{_lines(rendering.MAX_BLOCK_LINES + 1)}</li></ol>",
        f"<ul><li>{'<p>w</p>' * (rendering.MAX_BLOCK_LINES + 1)}</li></ul>",
        f"<p>{'word ' * (rendering.LINE_CHARS * rendering.MAX_BLOCK_LINES // 4)}</p>",
        # A row's cells are laid out together: their lines count together.
        "<table><tr>" + f"<td>{_lines(rendering.MAX_BLOCK_LINES // 2)}</td>" * 3 + "</tr></table>",
        # The HTML parser drops what lies past its depth limit: the PDF would lose "after".
        "<p>before</p>" + "<em>" * 300 + "deep" + "</em>" * 300 + "<p>after</p>",
        "<p>" + "<strong><em>" * 11 + "x" + "</em></strong>" * 11 + "</p>",
    ],
)
def test_text_the_pdf_cannot_print_whole_is_refused(body):
    with pytest.raises(BusinessError) as excinfo:
        rendering.sanitize_html(body)
    assert excinfo.value.error.code == "E14027"
    assert excinfo.value.detail["text"][0].code == "E14027"


@pytest.mark.parametrize(
    "body",
    [
        "<table><tr>"
        + f"<td>{'a' * 60}</td>" * rendering.MAX_TABLE_COLUMNS
        + "</tr><tr>"
        + f"<td>{'b' * 300}</td><td>{'c' * 300}</td>"
        + "</tr></table>",
        f"<p>{_lines(rendering.MAX_BLOCK_LINES - 5)}</p>",
        f"<ol><li>{_lines(rendering.MAX_BLOCK_LINES - 5)}</li></ol>",
        "<table><tr>" + f"<td>{_lines(rendering.MAX_BLOCK_LINES // 3)}</td>" * 2 + "</tr></table>",
        "<p>" + "<strong><em>" * 9 + "deep" + "</em></strong>" * 9 + "</p><p>after</p>",
    ],
)
def test_text_at_the_limits_is_accepted_and_prints_every_character(body):
    clean = rendering.sanitize_html(body)
    # Counted, not compared in order: the PDF's text reads a row's cells line by line,
    # and adds list markers. Nothing of the text may be missing.
    printed = Counter("".join(_pdf_lines(clean)).replace(" ", ""))
    assert Counter(rendering.plain_text(clean).replace(" ", "")) - printed == Counter()


def test_blank_html_says_nothing():
    for blank in ("", "  ", "<p></p>", "<p>&nbsp;</p>", "<p><br></p>"):
        assert rendering.is_blank(blank)
    assert not rendering.is_blank("<p>x</p>")


def test_html_becomes_renderer_blocks():
    blocks = rendering.html_to_blocks(
        "<p>Para <strong>bold</strong> <em>it</em><br>next</p>"
        "<ol><li>one</li><li>two</li></ol><ul><li>dot</li></ul>"
        "<table><tr><th>A</th><td>B</td></tr><tr><td>C</td></tr></table>"
    )
    assert blocks[0] == {"type": "paragraph", "text": "Para <b>bold</b> <i>it</i><br/>next"}
    assert blocks[1] == {"type": "list", "items": ["one", "two"], "ordered": True}
    assert blocks[2]["ordered"] is False
    assert blocks[3]["rows"] == [["<b>A</b>", "B"], ["C", ""]]
    assert rendering.html_to_blocks("") == []


def test_text_is_escaped_in_the_pdf_blocks():
    (block,) = rendering.html_to_blocks("<p>a &lt; b &amp; c</p>")
    assert block["text"] == "a &lt; b &amp; c"


def test_the_page_shows_heading_attendance_text_next_hearing_and_signature_block(ready, hearing):
    page = signing.render_page_html(ready)
    assert (
        page.index("Evidence of the complainant") > page.index("Heard.") > page.index("was present")
    )
    assert "<h1>Order</h1>" in page
    assert "Magistrate" in page and "Not signed" in page
    assert page.count("was present") == 3  # complainant, advocate for the complainant, accused
    assert "KL" not in page


def test_people_not_required_are_left_out_of_the_attendance_lines(hearing, order, staff):
    from apps.cases.selectors import get_attendance_roll
    from apps.hearings.services import courtroom

    roll = get_attendance_roll(hearing.case_id)
    marks = [
        {
            "attendee_type": e.type,
            "participant_id": e.participant_id,
            "mark": "NOT_REQUIRED" if i else "ABSENT",
        }
        for i, e in enumerate(roll)
    ]
    courtroom.set_attendance(hearing_id=hearing.pk, marks=marks, actor=staff)
    lines = rendering.attendance_sentences(hearing.pk)
    assert len(lines) == 1 and lines[0].endswith("was absent.")


def test_the_pdf_is_the_same_page_with_the_signer_and_number(ready, signer):
    Order.objects.filter(pk=ready.pk).update(number="C/ORD/7/2026", order_date=TODAY)
    ready.refresh_from_db()
    document = rendering.pdf_document(ready, signing_user=signer)
    texts = [b.get("text", "") for b in document["sections"][0]]
    assert any("C/ORD/7/2026" in t for t in texts)
    assert any("Heard." in t for t in texts)
    assert texts[-3:] == ["Signer", "Magistrate", "Date: 12 November 2026"]
    pdf = rendering.render_pdf(ready, signing_user=signer)
    assert pdf.startswith(b"%PDF")


def test_a_roznama_is_headed_roznama_and_uses_its_own_number(ready):
    document = rendering.pdf_document(
        ready, heading="Roznama", number="C/RZN/1/2026", entry_text="<p>Entry</p>"
    )
    texts = [b.get("text", "") for b in document["sections"][0]]
    assert "Roznama" in texts and any("C/RZN/1/2026" in t for t in texts)
    assert "Entry" in texts and not any("Heard." in t for t in texts)


def test_the_signature_box_fits_the_page_and_leaves_the_text_clear():
    box = rendering.SIGN_PLACEHOLDER
    assert box["page"] == -1
    assert box["x"] + box["width"] <= 595 and box["y"] + box["height"] <= rendering.BOTTOM_MARGIN


# -- selectors ------------------------------------------------------------------------------------


def test_order_status_for_hearings_reads_a_whole_day_in_one_order_query(
    case, courtroom, staff, signer, django_assert_max_num_queries
):
    from apps.hearings.tests.factories import make_case, schedule

    from .factories import started_hearing

    plain = schedule(make_case(courtroom), TODAY)
    sent_hearing = started_hearing(case, staff)
    order = drafting.create_in_hearing(hearing_id=sent_hearing.pk, actor=staff)[0]
    with django_assert_max_num_queries(2):
        status = selectors.order_status_for_hearings([plain.pk, sent_hearing.pk])
    assert status[plain.pk]["stages"] == ["NONE"]
    assert status[sent_hearing.pk]["stages"] == ["DRAFTING"]
    assert status[sent_hearing.pk]["order_id"] == order.pk


def test_an_order_sent_for_signing_matches_both_of_its_stages(ready, staff, hearing):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    status = selectors.order_status_for_hearings([hearing.pk])
    assert status[hearing.pk]["stages"] == ["AWAITING_SIGNATURE", "ORDER_DATA_TO_FILL"]
    assert status[hearing.pk]["next_hearing"]["date"] == ready.next_hearing_date


def test_the_diary_entry_contract_for_the_a_diary(ready):
    assert "Heard." in selectors.diary_entry(ready.pk)
    assert selectors.diary_entry(ready.pk.__class__(int=0)) is None


# -- notification ---------------------------------------------------------------------------------------


def test_signing_notifies_parties_on_commit_only(
    ready, staff, signer, django_capture_on_commit_callbacks, monkeypatch, complainant_user
):
    sent = []
    monkeypatch.setattr(
        notifications,
        "enqueue_sms",
        lambda key, to, ctx, correlation_id="": sent.append((key, ctx)),
    )
    monkeypatch.setattr(notifications, "enqueue_email", lambda *a, **k: None)
    lifecycle.send_for_signing(ready.pk, actor=staff)
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        signing.record_signed_file(ready.pk, "signed", "DSC", actor=signer)
    assert sent == []
    for callback in callbacks:
        callback()
    assert sent and sent[0][0] == "ORDER_SIGNED"
    assert set(sent[0][1]) == {"case_number", "case_title", "order_title", "order_date"}


def test_the_order_signed_template_is_seeded_and_renders():
    from apps.messaging.models import MessageTemplate

    template = MessageTemplate.objects.get(message_key="ORDER_SIGNED", message_type="sms")
    assert "{{order_title}}" in template.content


def test_lettered_lists_keep_their_style_in_the_pdf_blocks():
    blocks = rendering.html_to_blocks(
        '<ol type="a"><li>x</li></ol><ol><li>y</li></ol><ol type="1"><li>z</li></ol><ul><li>w</li></ul>'
    )
    assert blocks[0]["list_type"] == "a" and blocks[0]["ordered"] is True
    assert all("list_type" not in block for block in blocks[1:])


def test_a_lettered_list_prints_letters_in_the_pdf():
    pypdf = pytest.importorskip("pypdf")
    import io

    from apps.pdf.renderer import get_renderer

    def text(list_type):
        block = {"type": "list", "items": ["first", "second"], "ordered": True}
        if list_type:
            block["list_type"] = list_type
        pdf = get_renderer().render({"page": {"size": "A4"}, "sections": [[block]]}, {})
        return pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text()

    assert "a." in text("a") and "b." in text("a")
    assert "1." in text(None) and "a." not in text(None)


def test_a_long_lettered_list_gives_every_item_its_own_letters_in_the_pdf():
    pypdf = pytest.importorskip("pypdf")
    import io

    from apps.pdf.renderer import get_renderer

    block = {
        "type": "list",
        "items": [f"item{n:02d}" for n in range(1, 29)],
        "ordered": True,
        "list_type": "a",
    }
    pdf = get_renderer().render({"page": {"size": "A4"}, "sections": [[block]]}, {})
    text = "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(pdf)).pages)
    # Words, not lines: pypdf 7 extracts a marker and its item on one line, earlier ones apart.
    words = text.split()
    labels = [words[i - 1] for i, word in enumerate(words) if word.startswith("item")]
    assert labels[:3] == ["a.", "b.", "c."]
    assert labels[25:] == ["z.", "aa.", "ab."]
    assert len(set(labels)) == 28


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("<br/>", ""),
        (" <br/> <br/> x <br/> ", "x"),
        ("<br/>a<br/>b<br/><br/>", "a<br/>b"),
        ("  x  ", "x"),
        ("<br/>\n<br/>\t", ""),
    ],
)
def test_trim_breaks_keeps_inner_breaks_and_whitespace_rules(raw, expected):
    assert rendering._trim_breaks(raw) == expected


def test_a_long_run_of_breaks_is_trimmed_in_one_pass():
    blocks = rendering.html_to_blocks("<br>" * 50_000 + "text")
    assert blocks == [{"type": "paragraph", "text": "text"}]


def test_top_level_inline_markup_and_its_tail_are_one_paragraph():
    blocks = rendering.html_to_blocks("<strong>Not</strong> allowed.")
    assert blocks == [{"type": "paragraph", "text": "<b>Not</b> allowed."}]
    blocks = rendering.html_to_blocks("Lead <em>em</em> mid<br>line<p>Para</p>tail <u>u</u>")
    assert [b["text"] for b in blocks] == ["Lead <i>em</i> mid<br/>line", "Para", "tail <u>u</u>"]


def test_real_block_boundaries_stay_and_a_lone_break_adds_nothing():
    blocks = rendering.html_to_blocks(
        "<p>a</p><br><ol><li>x</li></ol><p>b</p><table><tr><td>c</td></tr></table>"
    )
    assert [b["type"] for b in blocks] == ["paragraph", "list", "paragraph", "table"]


def test_a_table_without_cells_draws_nothing():
    for empty in ("<table></table>", "<table><tr></tr></table>"):
        assert rendering.html_to_blocks(f"<p>Heard.</p>{empty}") == [
            {"type": "paragraph", "text": "Heard."}
        ]


def test_paragraphs_in_a_list_item_keep_their_own_lines_in_the_pdf():
    clean = rendering.sanitize_html("<ol><li><p>first</p><p>second</p></li><li>plain</li></ol>")
    [block] = rendering.html_to_blocks(clean)
    assert block["items"] == ["first<br/>second", "plain"]


def test_paragraphs_in_a_table_cell_keep_their_own_lines_in_the_pdf():
    clean = rendering.sanitize_html(
        "<table><tr><td><p>100</p><p>200</p></td><td><strong><p>a</p><p>b</p></strong></td>"
        "<td>c</td></tr></table>"
    )
    [block] = rendering.html_to_blocks(clean)
    assert block["rows"] == [["100<br/>200", "<b>a<br/>b</b>", "c"]]


def test_a_header_cell_is_bold_in_the_pdf_as_on_the_page():
    clean = rendering.sanitize_html(
        "<table><tr><th>Exhibit</th><th></th></tr><tr><td>P1</td><td>x</td></tr></table>"
    )
    [block] = rendering.html_to_blocks(clean)
    assert block["rows"] == [["<b>Exhibit</b>", ""], ["P1", "x"]]
    assert "Exhibit" in _pdf_lines(clean)[0]


def test_a_table_cell_taller_than_a_page_prints_every_line_in_the_pdf(ready, signer):
    pypdf = pytest.importorskip("pypdf")
    import io

    lines = [f"line {n:03d}" for n in range(120)]
    ready.text = rendering.sanitize_html(f"<table><tr><td>{'<br>'.join(lines)}</td></tr></table>")
    pdf = rendering.render_pdf(ready, signing_user=signer)
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    text = "\n".join(page.extract_text() for page in reader.pages).splitlines()
    assert len(reader.pages) > 1
    assert [line.strip() for line in text if line.strip().startswith("line ")] == lines


def test_many_paragraphs_in_one_list_item_each_keep_their_own_line():
    [block] = rendering.html_to_blocks("<ul><li>" + "<p>x</p>" * 25_000 + "</li></ul>")
    assert block["items"] == ["<br/>".join(["x"] * 25_000)]


def test_text_around_a_paragraph_in_an_item_starts_a_new_line():
    [block] = rendering.html_to_blocks(
        "<ul><li>lead<p>a</p>tail</li><li><p>x</p><br><p>y</p></li><li><p></p><p>z</p></li></ul>"
    )
    assert block["items"] == ["lead<br/>a<br/>tail", "x<br/><br/>y", "z"]


def test_the_roznama_entry_is_not_wrapped_in_order_lines_again(ready, staff, hearing):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    order = Order.objects.get(pk=ready.pk)
    entry = "<p>Complainant was present.</p><p>Entry.</p><p>Next hearing: x.</p>"
    doc = rendering.pdf_document(order, entry_text=entry, heading="Roznama")
    texts = [b.get("text", "") for b in doc["sections"][0]]
    assert sum("Entry." in t for t in texts) == 1
    assert sum("was present" in t for t in texts) == 1
    assert not any(t.startswith("Next hearing") and "x." not in t for t in texts)
    plain = rendering.pdf_document(order)
    plain_texts = [b.get("text", "") for b in plain["sections"][0]]
    assert any("was present" in t for t in plain_texts)
    assert any(t.startswith("Next hearing") for t in plain_texts)


def test_a_failed_summary_lookup_does_not_stop_the_later_commit_hooks(monkeypatch):
    from apps.orders.services import notifications

    def broken(case_ids):
        raise RuntimeError("database gone")

    monkeypatch.setattr(notifications, "get_case_summaries", broken)
    notifications._notify(
        "case-id", notifications.ORDER_SIGNED, "order-id", "Order", datetime.date(2026, 1, 1)
    )  # logs, never raises
