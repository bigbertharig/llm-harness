#!/usr/bin/env python3
"""Reconcile one durable delayed job after a Harness caller restart."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from harness_core.jobs import DelayedJobSupervisor
from harness_core.recorder import RunRecorder
from harness_core.recovery import decide_job_recovery


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--journal-root', required=True, type=Path)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--job-id', required=True)
    args = parser.parse_args()
    recorder = RunRecorder.resume(args.journal_root, args.run_id)
    decision = decide_job_recovery(recorder.state, args.job_id)
    if decision.action == 'reconcile':
        print(json.dumps({'status': 'pending', 'job_id': args.job_id,
                          'attempt': decision.attempt}))
        return 2
    if decision.action == 'fail':
        print(json.dumps({'status': 'inconsistent', 'reason': decision.reason}))
        return 1
    supervisor = DelayedJobSupervisor(args.journal_root / 'jobs')
    receipt = supervisor.read_receipt(args.job_id, decision.attempt)
    if receipt is None:
        print(json.dumps({'status': 'missing_receipt', 'job_id': args.job_id}))
        return 1
    delivered = supervisor.deliver_terminal(recorder, args.job_id, receipt)
    print(json.dumps({'status': receipt['status'], 'job_id': args.job_id,
                      'exit_code': receipt.get('exit_code'),
                      'delivered_now': delivered is not None,
                      'receipt_ref': receipt['receipt_ref']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
