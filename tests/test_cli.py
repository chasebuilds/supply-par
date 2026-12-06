import csv
import io
import json
from pathlib import Path

import pytest

from supply_par import __version__
from supply_par.cli import main
from supply_par.policy import POLICY_TOML

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
INPUTS = [str(EX / n) for n in ("items.csv", "locations.csv", "par.csv", "transactions.csv")]


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


def test_rules(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 12 and out[0].startswith("PL001  error")


def test_policy_to_stdout_and_file(capsys, tmp_path):
    assert main(["policy"]) == 0 and capsys.readouterr().out == POLICY_TOML
    f = tmp_path / "p.toml"
    assert main(["policy", "-o", str(f)]) == 0 and f.read_text(encoding="utf-8") == POLICY_TOML


def test_demo_inputs_only(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only"]) == 0
    assert sorted(p.name for p in (tmp_path / "d").iterdir()) == [
        "items.csv", "locations.csv", "par.csv", "policy.toml", "transactions.csv"]
    assert "wrote 5 files" in capsys.readouterr().out


def test_check_with_rule_filter(capsys):
    assert main(["check", *INPUTS, "--rule", "pl005"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 4 and {r["rule"] for r in rows} == {"PL005"}


def test_check_error_rule_exits_one(capsys):
    assert main(["check", *INPUTS, "--rule", "PL001"]) == 1
    capsys.readouterr()


def test_unknown_rule(capsys):
    assert main(["check", *INPUTS, "--rule", "PL099"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_as_of_moves_the_future_line(capsys):
    assert main(["check", *INPUTS, "--rule", "PL008", "--as-of", "2026-07-31"]) == 0
    assert capsys.readouterr().out.count("\n") == 1


def test_bad_as_of(capsys):
    assert main(["report", *INPUTS, "--as-of", "2026-06-31"]) == 2
    assert "--as-of" in capsys.readouterr().err


def test_bad_policy_file(capsys, tmp_path):
    f = tmp_path / "p.toml"
    f.write_text("[nope]\n", encoding="utf-8")
    assert main(["report", *INPUTS, "--policy", str(f)]) == 2
    assert "unknown policy section" in capsys.readouterr().err


def test_missing_input(capsys, tmp_path):
    assert main(["report", str(tmp_path / "x.csv"), *INPUTS[1:]]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_recommend_changes_only(capsys):
    assert main(["recommend", *INPUTS, "--changes-only"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows and all(r["action"] != "keep" for r in rows)


def test_report_to_file(tmp_path):
    out = tmp_path / "r.json"
    assert main(["report", *INPUTS, "--format", "json", "-o", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["tool"] == "supply-par"


def test_policy_changes_the_suggestions(capsys, tmp_path):
    f = tmp_path / "p.toml"
    f.write_text(POLICY_TOML.replace("standard = 95", "standard = 80"), encoding="utf-8")
    assert main(["report", *INPUTS, "--format", "json", "--policy", str(f)]) == 0
    low = json.loads(capsys.readouterr().out)["totals"]["suggested_par_value"]
    assert main(["report", *INPUTS, "--format", "json"]) == 0
    base = json.loads(capsys.readouterr().out)["totals"]["suggested_par_value"]
    assert low < base


def test_module_entry_point():
    import subprocess
    import sys

    r = subprocess.run([sys.executable, "-m", "supply_par", "rules"], capture_output=True,
                       text=True, check=False, cwd=ROOT)
    assert r.returncode == 0 and "PL012" in r.stdout
