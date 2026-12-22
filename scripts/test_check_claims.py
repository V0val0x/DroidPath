"""Tests for scripts/check_claims.py (no network, no device)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import check_claims  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def messages(text, path):
    return [v.message for v in check_claims.find_violations(text, path)]


def test_flags_forbidden_phrases():
    for phrase in ["sub-millisecond", "<1 ms", "7,575", "7 575", "0.32 ms"]:
        found = check_claims.find_violations(f"Reads are {phrase} fast.\n", "docs/benchmarks.md")
        assert found, phrase
        assert found[0].line == 1
        assert phrase in found[0].message


def test_forbidden_phrase_allowed_only_in_compatibility():
    text = "ok (0.32 ms)\n"
    assert check_claims.find_violations(text, "docs/compatibility.md") == []
    assert check_claims.find_violations(text, "docs/habr_article.md")


def test_flags_latency_number_without_log_link():
    text = "Reads take 37.68 ms on a Pixel.\n"
    assert check_claims.find_violations(text, "README.md")
    assert check_claims.find_violations("Чтение занимает 37.68 мс.\n", "README_RU.md")
    assert check_claims.find_violations("<p>Reads take 12 ms</p>\n", "docs/index.html")


def test_accepts_latency_number_with_log_link():
    text = "Reads take 37.68 ms ([log](benchmarks/logs/agentic_live_2026-12-08.json)).\n"
    assert check_claims.find_violations(text, "README.md") == []
    para = "Reads take 37.68 ms.\nMethod: see [benchmarks](docs/benchmarks.md).\n"
    assert check_claims.find_violations(para, "README.md") == []


def test_table_rows_are_checked_individually():
    text = (
        "| a | b |\n|---|---|\n"
        "| 5 ms | [log](benchmarks/logs/x.json) |\n"
        "| 7 ms | nothing |\n"
    )
    found = check_claims.find_violations(text, "README.md")
    assert [v.line for v in found] == [4]


def test_latency_rule_only_for_storefront_files():
    assert check_claims.find_violations("takes 5 ms\n", "docs/computer-use.md") == []


def test_no_numbers_no_violations():
    assert check_claims.find_violations("Fast and small.\n", "README.md") == []


def test_main_exit_codes(tmp_path, capsys):
    bad = tmp_path / "README.md"
    bad.write_text("takes 5 ms\n")
    assert check_claims.main([str(bad)]) == 1
    assert "README.md:1:" in capsys.readouterr().out
    good = tmp_path / "ok.md"
    good.write_text("fine\n")
    assert check_claims.main([str(good)]) == 0


def test_current_readme_is_clean():
    for name in ["README.md", "README_RU.md", "docs/index.html"]:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert check_claims.find_violations(text, name) == [], name


def test_bypass_nbsp_and_entities_in_latency_number():
    assert check_claims.find_violations("takes 37&nbsp;ms\n", "docs/index.html")
    assert check_claims.find_violations("takes 37 ms\n", "README.md")
    assert check_claims.find_violations("takes 37&#160;ms\n", "README.md")


def test_bypass_spelled_out_units():
    assert check_claims.find_violations("takes 37 milliseconds\n", "README.md")
    assert check_claims.find_violations("занимает 37 миллисекунд\n", "README_RU.md")


def test_bypass_forbidden_phrase_variants():
    for text in ["0.32&nbsp;ms", "submillisecond", "sub millisecond", "sub‑millisecond",
                 "Sub–Millisecond", "&lt;1&nbsp;ms"]:
        assert check_claims.find_violations(f"fast: {text}\n", "docs/benchmarks.md"), text


def test_normalisation_keeps_line_numbers():
    text = "ok\n\nline&nbsp;three\ntakes 5&nbsp;ms\n"
    assert [v.line for v in check_claims.find_violations(text, "README.md")] == [4]


def test_ru_table_row():
    text = "| a | b |\n|---|---|\n| 5 мс | нет |\n| 6 мс | [лог](benchmarks/logs/x.json) |\n"
    assert [v.line for v in check_claims.find_violations(text, "README_RU.md")] == [3]


def test_list_items_are_checked_individually():
    text = "- 5 ms\n- see benchmarks/logs/x.json\n"
    assert [v.line for v in check_claims.find_violations(text, "README.md")] == [1]


def test_scans_html_assets_for_forbidden_phrases():
    html_text = "<div>Sub-millisecond accessibility streaming</div>\n<b>0.32&nbsp;ms</b>\n"
    found = check_claims.find_violations(html_text, "assets/social-card.html")
    assert [v.line for v in found] == [1, 2]


def _json_run(tmp_path, capsys, name, text):
    import json
    f = tmp_path / name
    f.write_text(text)
    code = check_claims.main(["--json", str(f)])
    return code, json.loads(capsys.readouterr().out), str(f)


def test_json_clean_input(tmp_path, capsys):
    code, data, _ = _json_run(tmp_path, capsys, "README.md", "Fast and small.\n")
    assert code == 0
    assert data == []


def test_json_forbidden_phrase(tmp_path, capsys):
    code, data, path = _json_run(tmp_path, capsys, "notes.md", "ok\nSub-millisecond reads\n")
    assert code == 1
    assert len(data) == 1
    assert data[0]["path"] == path
    assert data[0]["line"] == 2
    assert data[0]["message"]


def test_json_latency_without_log_link(tmp_path, capsys):
    code, data, _ = _json_run(tmp_path, capsys, "README.md", "Reads take 37 ms.\n")
    assert code == 1
    assert [d["line"] for d in data] == [1]
    assert set(data[0]) == {"path", "line", "message"}
    assert data[0]["message"]


def test_json_two_files_combined_list(tmp_path, capsys):
    import json
    a = tmp_path / "README.md"
    a.write_text("Reads take 5 ms.\n")
    b = tmp_path / "notes.md"
    b.write_text("ok\nok\n7,575 things\n")
    assert check_claims.main(["--json", str(a), str(b)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert sorted((d["path"], d["line"]) for d in data) == sorted([(str(a), 1), (str(b), 3)])
