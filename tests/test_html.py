import re
from datetime import date
from html.parser import HTMLParser

import pytest
from demo_data import AN
from helpers import daily, run, with_policy

from supply_par.html_report import TABS, columns, hbar, nice_ticks, onhand_steps, to_html

HTML = to_html(AN)


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.ids, self.bad = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag not in ("meta", "line", "rect", "circle", "polyline", "br", "input"):
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag in ("line", "rect", "circle", "polyline"):
            return
        if not self.stack or self.stack[-1] != tag:
            self.bad.append(tag)
        else:
            self.stack.pop()


def test_html_is_well_nested():
    p = Tags()
    p.feed(HTML)
    assert p.bad == [] and p.stack == []
    assert len(p.ids) == len(set(p.ids))


@pytest.mark.parametrize("tab", [k for k, _ in TABS])
def test_every_tab_has_a_section_and_a_nav_link(tab):
    assert f'<section id="{tab}"' in HTML and f'href="#{tab}"' in HTML


def test_only_the_overview_is_shown_first():
    shown = re.findall(r'<section id="(\w+)"(?! hidden)', HTML)
    assert shown == ["overview"]


def test_no_external_assets():
    assert not re.search(r'(src|href)="https?://', HTML)
    assert "<link" not in HTML and "@import" not in HTML


def test_theme_support():
    assert "prefers-color-scheme:dark" in HTML and ':root[data-theme=dark]' in HTML
    assert 'id="theme"' in HTML and "theme')" in HTML


def test_glass_look():
    assert "backdrop-filter:blur" in HTML and "border-radius:999px" in HTML


def test_title_and_note():
    assert "<title>supply-par report</title>" in HTML
    assert "All data is synthetic" in HTML and "not a purchasing system" in HTML


def test_story_and_formula_in_page():
    assert "Blood culture bottle set, aerobic and anaerobic at ED-1" in HTML
    assert "suggested par = mean &times; (R + L) + z &times; sd" in HTML
    assert "2.326" in HTML and "1.645" in HTML


def test_par_table_has_every_location_item():
    body = HTML.split('id="partable"')[1].split("</table>")[0]
    assert body.count("<tr data-g=") == len(AN.recs)


def test_filter_buttons_match_actions():
    for a, n in AN.totals["actions"].items():
        if n:
            assert f'data-k="{a.replace(" ", "-")}">{a} ({n})</button>' in HTML


def test_findings_table_lists_every_issue():
    body = HTML.split('id="issuetable"')[1].split("</table>")[0]
    assert body.count("<tr data-g=") == len(AN.issues)


def test_text_is_escaped():
    assert "<script>alert" not in to_html(AN).replace("<script>(", "")


def test_small_dataset_renders_without_story():
    html = to_html(run(daily(per_day=2, open_qty=2), with_policy(as_of=date(2026, 6, 30))))
    assert "No story found." in html and html.endswith("</html>\n")


@pytest.mark.parametrize("top,want", [(0, [0.0, 1.0]), (9, [0, 5, 10]),
                                      (13, [0, 5, 10, 15]), (100, [0, 50, 100])])
def test_nice_ticks(top, want):
    assert nice_ticks(top) == want


def test_empty_charts_say_nothing_to_show():
    assert "Nothing to show" in hbar([], "x") and "Nothing to show" in columns([], "x")
    assert "Nothing to show" in onhand_steps([], date(2026, 1, 1), 1, 1, "x")


def test_onhand_marks_zero_days_and_weekends():
    svg = onhand_steps([3, 0, 2, 0, 1, 1, 1], date(2026, 6, 26), 4, 6, "x")
    assert svg.count('class="out"') == 2 and svg.count('class="band"') == 2
    assert "par now 4" in svg and "suggested 6" in svg


def test_change_tile_says_what_it_adds_up():
    a = AN.totals["actions"]
    want = (f"Raise or add / lower or remove</div><div class=\"v\">"
            f"{a['raise'] + a['add to par']} / {a['lower'] + a['remove from par']}<")
    assert want in HTML
