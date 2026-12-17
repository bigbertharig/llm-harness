"""Resolve literal excerpts only inside the exact workspace reads shown to a worker."""
import re

from workspace_read_mcp import call


def resolve(root, calls, answer):
    quotes = re.findall(r"(?m)^QUOTE: (.{4,500})$", answer)
    if not quotes or len(quotes) > 12:
        raise ValueError("expected 1–12 literal excerpts")
    hits = {quote: set() for quote in quotes}
    for row in calls:
        name = row.get("tool")
        if row.get("is_error") or name not in ("read_workspace_file", "read_workspace_document_chunk"):
            continue
        evidence = row["evidence"]
        key = "sha256" if name == "read_workspace_file" else "snapshot_sha256"
        data = call(root, name, row["arguments"])
        if not evidence.get(key) or evidence[key] != data[key] or data["path"] != evidence["path"]:
            raise ValueError("workspace snapshot changed")
        if name == "read_workspace_file":
            first = data["start_line"]
        else:
            first = data["first_line"]
        for number, line in enumerate(data["content"].split("\n"), first):
            for quote in hits:
                if quote in line:
                    hits[quote].add((data["path"], number, data[key]))
    if any(len(locations) != 1 for locations in hits.values()):
        raise ValueError("unseen or ambiguous source excerpt")
    result = []
    for quote, locations in hits.items():
        path, line, digest = next(iter(locations))
        result.append(dict(path=path, line=line, sha256=digest, quote=quote))
    return result
