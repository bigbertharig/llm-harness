#!/usr/bin/env python3
"""Independent worker for one operator-approved delayed Harness job."""
from __future__ import annotations
import json
from pathlib import Path
import sys
from harness_core.jobs import DelayedJobSupervisor
from harness_core.recorder import RunRecorder


def main(path: Path) -> None:
    if path.is_symlink() or path.stat().st_size > 64 * 1024:
        raise ValueError('unsafe delayed-job worker configuration')
    config = json.loads(path.read_text())
    recorder = RunRecorder.resume(config['journal_root'], config['run_id'])
    supervisor = DelayedJobSupervisor(config['jobs_root'])
    cancel = Path(config['cancel_path']) if config['cancel_path'] else None
    supervisor.run(
        recorder, tool_call_id=config['tool_call_id'], job_id=config['job_id'],
        attempt=config['attempt'], session_id=config['session_id'],
        argv=config['argv'], timeout_s=config['timeout_s'], cwd=config['cwd'],
        cancel_requested=(lambda: cancel is not None and cancel.exists()))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
