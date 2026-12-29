"""The watch owns only its checkout and never updates the adoption ledger."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import upstream_watch as watch


def test_refresh_is_local_and_preserves_failures(tmp_path, monkeypatch):
    root = tmp_path / "harness"
    root.mkdir()
    other = tmp_path / "benchmarking"
    other.mkdir()
    source = (watch.ROOT / "EXTERNAL_REPOS.md").read_text(encoding="utf-8")
    for folder in (root, other):
        (folder / "EXTERNAL_REPOS.md").write_text(source, encoding="utf-8")
    ledger = root / "UPSTREAM.md"
    ledger.write_text("reviewed")
    monkeypatch.setattr(watch, "ROOT", root)
    monkeypatch.setattr(watch, "discover", lambda path: set())
    monkeypatch.setattr(
        watch,
        "head",
        lambda name: "updated" if name == "walidboulanouar/freefall" else None,
    )
    monkeypatch.setattr(sys, "argv", ["watch", "--refresh"])
    assert watch.main() == 1
    updated = (root / "EXTERNAL_REPOS.md").read_text(encoding="utf-8")
    assert (
        sum(
            a != b
            for a, b in zip(source.splitlines(), updated.splitlines(), strict=True)
        )
        == 1
    )
    assert "updated |" in updated and ledger.read_text() == "reviewed"
    assert (other / "EXTERNAL_REPOS.md").read_text(encoding="utf-8") == source
    monkeypatch.setattr(sys, "argv", ["watch", "--refresh", str(other)])
    with pytest.raises(SystemExit):
        watch.main()
