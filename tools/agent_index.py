"""Search or verify the common section of sibling AGENTS.md guides."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REPOS = ("llm-harness", "llm-gateway", "benchmarking", "llm_orchestration")
START = "<!-- fleet-index:start -->"
END = "<!-- fleet-index:end -->"


def split(text):
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("expected one ordered fleet-index marker pair")
    before, rest = text.split(START)
    middle, after = rest.split(END)
    return before, START + middle + END, after


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["find", "check", "sync"])
    parser.add_argument("query", nargs="?")
    args = parser.parse_args(argv)
    if (args.mode == "find") != bool(args.query):
        parser.error("only find takes a required search term")
    base = root.parent
    source = root / "AGENTS.md"
    block = split(source.read_text(encoding="utf8"))[1]
    if args.mode == "find":
        hits = [line for line in block.splitlines() if line.startswith("| ")
                and args.query.casefold() in line.casefold()]
        for line in hits:
            print(line)
        return 0 if hits else 1

    guides = [base / name / "AGENTS.md" for name in REPOS]
    workspace = base / "AGENTS.md"
    if workspace.is_file() and START in workspace.read_text(encoding="utf8"):
        guides.append(workspace)
    pending = []
    for path in guides:
        if not path.is_file() or path.is_symlink():
            parser.error(f"missing or symlinked guide: {path}")
        raw = path.read_bytes()
        try:
            _, existing, _ = split(raw.decode("utf8"))
        except ValueError as exc:
            parser.error(f"{path}: {exc}")
        if existing.replace("\r\n", "\n") != block:
            replacement = block.replace("\n", "\r\n") if "\r\n" in existing else block
            pending.append((path, raw.replace(existing.encode(), replacement.encode())))
    for ref in re.findall(r"\x60([^ \x60\n]+/[^\x60\n]+)\x60", block):
        if ref.split("/")[0] not in REPOS or not (base / ref).is_file():
            parser.error(f"missing index target: {ref}")
    for path, data in pending:
        if args.mode == "sync":
            path.write_bytes(data)
            print("updated", path)
        else:
            print("stale", path)
    print(f"{len(guides)} guides checked, {len(pending)} differences")
    return int(bool(pending) and args.mode == "check")


if __name__ == "__main__":
    raise SystemExit(main())
