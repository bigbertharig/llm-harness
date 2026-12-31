import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import agent_index as index


def test_refresh_preserves_host_notes_and_stops_on_bad_markers(tmp_path):
    root = tmp_path / "llm-harness"
    for repo in index.REPOS:
        folder = tmp_path / repo
        folder.mkdir()
        (folder / "AGENTS.md").write_bytes(
            f"{repo}\r\n{index.START}\r\nold\r\n{index.END}\r\nkeep\r\n".encode())
    shared = f"{index.START}\n| JSON |\n{index.END}"
    (root / "AGENTS.md").write_text(shared)
    workspace = tmp_path / "AGENTS.md"
    workspace.write_text("unrelated")
    assert index.main(["find", "json"], root) == 0
    assert index.main(["check"], root) == 1
    assert index.main(["sync"], root) == 0
    assert index.main(["check"], root) == 0
    assert workspace.read_text() == "unrelated"
    guide = tmp_path / "benchmarking" / "AGENTS.md"
    assert guide.read_bytes() == ("benchmarking\r\n" + shared.replace("\n", "\r\n") + "\r\nkeep\r\n").encode()
    guide.write_text("missing markers")
    with pytest.raises(SystemExit):
        index.main(["sync"], root)
    assert guide.read_text() == "missing markers"


def test_unresolved_tool_path_fails_before_sync(tmp_path):
    for repo in index.REPOS:
        folder = tmp_path / repo
        folder.mkdir()
        (folder / "AGENTS.md").write_text(f"{index.START}\n| `llm-harness/missing.py` |\n{index.END}")
    with pytest.raises(SystemExit):
        index.main(["check"], tmp_path / "llm-harness")
