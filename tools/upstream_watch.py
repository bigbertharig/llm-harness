"""Check public GitHub source credits without changing any reference checkout.

Harness-local adaptation of the Big Bertha Benchmarking watch format.
--offline checks coverage, default queries GitHub, --refresh updates only the
observed head columns on successful lookups. A review pin never moves here.
"""

import argparse
import concurrent.futures
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLUG = r"[\w.-]+/[\w.-]+"
SOURCE = re.compile(r"(?:https?://|git@)github\.com[/:](" + SLUG + ")", re.I | re.ASCII)
ENTRY = re.compile(
    r"^\| \[(" + SLUG + r")\]\(https://github\.com/\1\) \| (.*?) \| (.*?) \| (.*?) \|$",
    re.ASCII,
)
IGNORE = {"example/project", "en/code-security"}
MARKER = "## Upstream watch"


def discover(root):
    files = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        .decode()
        .split("\0")
    )
    names = set()
    for f in files:
        path = root / f
        if not f or path.is_symlink() or not path.is_file():
            continue
        if (
            path.suffix
            not in {
                ".md",
                ".sh",
                ".py",
                ".toml",
                ".yml",
                ".yaml",
                ".json",
                ".rs",
                ".cpp",
                ".c",
                ".txt",
            }
            and "Dockerfile" not in path.name
        ):
            continue
        if path.name.endswith("lock.json") or path.stat().st_size > 2_000_000:
            continue
        body = path.read_text(errors="replace")
        if f == "EXTERNAL_REPOS.md":
            body = body.partition(MARKER)[0]
        for token in SOURCE.findall(body):
            name = token.rstrip(".").removesuffix(".git").lower()
            if name not in IGNORE and not name.startswith("bigbertharig/"):
                names.add(name)
    return names


def head(name):
    # Query only reviewed entries, never arbitrary URLs extracted from files.
    try:
        data = subprocess.check_output(
            [
                "git",
                "-c",
                "credential.interactive=false",
                "ls-remote",
                "--symref",
                f"https://github.com/{name}.git",
                "HEAD",
            ],
            text=True,
            timeout=15,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    match = re.fullmatch(
        r"ref: refs/heads/([\w./-]+)\s+HEAD\s+([0-9a-f]{40})\s+HEAD\s*", data
    )
    if not match:
        return None
    branch, sha = match.groups()
    return f"[{branch} {sha[:12]}](https://github.com/{name}/commit/{sha})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--offline", action="store_true")
    opts.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    path = ROOT / "EXTERNAL_REPOS.md"
    body = path.read_text(encoding="utf-8")
    lines = body.partition(MARKER)[2].splitlines()
    rows = [line for line in lines if line.startswith("| [")]
    records = [m.groups() for line in rows if (m := ENTRY.fullmatch(line))]
    keys = {r[0].lower() for r in records}
    if body.count(MARKER) != 1 or not keys or len(keys) != len(rows):
        parser.error("missing, malformed or duplicate Harness watch entries")
    missing = sorted(discover(ROOT) - keys)
    print(len(records), "tracked, uncovered", missing)
    status = int(bool(missing))
    if args.offline:
        return status
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        names = [r[0] for r in records]
        heads = dict(zip(names, pool.map(head, names)))
    today = datetime.now(timezone.utc).date().isoformat()
    original = body
    for name, role, previous, stamp in records:
        latest = heads[name]
        if not latest:
            print("unresolved", name)
            status = 1
            continue
        if latest != previous:
            print(name, previous.split("]")[0], "=>", latest.split("]")[0])
            if not args.refresh:
                status = 1
        if args.refresh:
            prefix = f"| [{name}](https://github.com/{name}) | {role} | "
            body = body.replace(
                prefix + f"{previous} | {stamp} |", prefix + f"{latest} | {today} |"
            )
    if body != original:
        if path.is_symlink() or path.read_text(encoding="utf-8") != original:
            raise RuntimeError("Unsafe or concurrent watch list edit")
        path.write_text(body, encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
