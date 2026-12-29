"""Check the reviewed external wheel before enabling the window backend."""

import hashlib
from pathlib import Path
from importlib.metadata import version
from importlib.util import find_spec

PIN = "a85dec96ac00fbbd59b36a1f308a3b57c9a1c16a"


def verify_source():
    """Detect a same-version wheel from a different revision before serving."""
    root = Path(find_spec("freefall").origin).parent
    digest = hashlib.sha256()
    for file in sorted(root.rglob("*.py")):
        src = file.read_bytes().replace(b"\r\n", b"\n")
        digest.update(
            file.relative_to(root).as_posix().encode()
            + b"\0"
            + hashlib.sha256(src).digest()
        )
    if (
        version("freefall") != "0.3.1"
        or digest.hexdigest()
        != "abce0359816ed923ad337e01b761e7abb5ffa208349332b4598b45b4e90edcf6"
    ):
        raise RuntimeError(f"Install Freefall from {PIN}")
