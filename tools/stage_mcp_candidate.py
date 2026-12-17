"""Record a third-party MCP candidate from a local Git checkout without running it."""
import argparse
import json
from pathlib import Path
import re
import subprocess


def stage(repo: Path, slug: str, scope: str, out: Path):
    if not re.fullmatch(r"[a-z0-9_-]{1,48}",slug) or scope not in ("Internal","Outgoing"):
        raise ValueError("Choose a short identifier and an Internal or Outgoing scope")
    revision = subprocess.check_output(
        ["git","-C",str(repo),"rev-parse","--verify","HEAD^{commit}"],text=True).strip()
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}",revision):
        raise ValueError("Expected a committed snapshot")
    record = dict(scope=scope, revision=revision, source="Community", status="review",
                  checks=["publisher","dependencies","data sent","account scopes",
                          "tool schemas","writes","result limits","offline tests"])
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (out/(slug+".json")).open("x") as f:
        json.dump(record,f,indent=2)
    return record


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo",type=Path)
    p.add_argument("slug")
    p.add_argument("scope",choices=("Internal","Outgoing"))
    p.add_argument("out",type=Path,help="Gateway MCP candidates directory")
    args=p.parse_args()
    print(json.dumps(stage(**vars(args))))
