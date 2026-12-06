"""The committed examples are exactly what the generator writes, byte for byte."""

import csv
import json
from pathlib import Path

import pytest

from supply_par.cli import main
from supply_par.demo import PLANTED

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())
INPUTS = [str(EX / n) for n in ("items.csv", "locations.csv", "par.csv", "transactions.csv")]


def test_expected_files_are_committed():
    assert COMMITTED == ["items.csv", "locations.csv", "out/issues.csv", "out/par_changes.csv",
                         "out/report.html", "out/report.json", "out/report.txt", "par.csv",
                         "policy.toml", "transactions.csv"]


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == (
        EX / "out" / "report.html").read_bytes()


def test_report_json_parses_and_matches_planted():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    assert data["totals"]["issues"] == sum(PLANTED.values())
    assert {r: v["count"] for r, v in data["rules"].items()} == PLANTED
    assert data["tool"] == "supply-par" and "synthetic" in data["note"]
    assert data["story"]["stockout"]["location"] == "ED-1" and data["money"] == "integer cents"


def test_issues_csv_lists_every_finding():
    with (EX / "out" / "issues.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == sum(PLANTED.values())
    assert {r["rule"] for r in rows} == {f"PL{n:03d}" for n in range(1, 13)}


def test_par_changes_csv_has_one_row_per_location_item():
    with (EX / "out" / "par_changes.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    assert len(rows) == data["totals"]["location_items"]
    assert rows[0]["action"] == "raise" and rows[-1]["action"] == "keep"


def test_gitattributes_forces_lf_for_everything_text():
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in attrs and "*.png binary" in attrs
    assert "*.csv text eol=lf" in attrs


def test_policy_example_is_the_built_in_policy():
    from supply_par.policy import POLICY_TOML

    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_check_on_committed_inputs_reports_every_planted_finding(capsys):
    assert main(["check", *INPUTS, "--policy", str(EX / "policy.toml")]) == 1
    assert capsys.readouterr().out == (EX / "out" / "issues.csv").read_text(encoding="utf-8")


def test_recommend_on_committed_inputs_matches(capsys):
    assert main(["recommend", *INPUTS]) == 0
    assert capsys.readouterr().out == (EX / "out" / "par_changes.csv").read_text(
        encoding="utf-8")


@pytest.mark.parametrize("fmt,name", [("text", "report.txt"), ("json", "report.json"),
                                      ("html", "report.html")])
def test_report_on_committed_inputs_matches(capsys, fmt, name):
    assert main(["report", *INPUTS, "--format", fmt]) == 0
    assert capsys.readouterr().out == (EX / "out" / name).read_text(encoding="utf-8")
