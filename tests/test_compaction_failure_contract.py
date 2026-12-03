"""Compaction failure must not silently continue on a partial summary."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from project_agent import run_agent

class CompactionFailureContract(unittest.TestCase):
    def test_truncated_summary_aborts_without_answering(self):
        roster = {'data': [{'id': 'gpu-rig/test', 'model': 'test:1b',
                            'state': 'ready', 'context_length': 4096,
                            'output_limit': 1024}]}
        turns = [{'prompt': f'log {i}: ' + 'older context ' * 45,
                  'answer': 'ack ' * 125} for i in range(7)]
        calls = []
        def complete(*args):
            calls.append(args)
            return {'choices': [{'message': {'role': 'assistant',
                    'content': 'partial summary'}, 'finish_reason': 'length'}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch('project_agent.fetch_ready_roster', return_value=roster):
                with self.assertRaisesRegex(ValueError, 'summary is incomplete'):
                    run_agent(gateway='http://fake', route='gpu-rig/test',
                              expected_model='test:1b', prompt='What happened?',
                              agent_type='coding', tool_profile='none',
                              context_policy='conversation', prior_turns=turns,
                              journal_root=root, run_id='truncated',
                              complete=complete)
            events = [json.loads(line)['type'] for line in
                      (root / 'truncated.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertIn('compaction.started', events)
        self.assertIn('compaction.aborted', events)
        self.assertNotIn('compaction.committed', events)
        self.assertNotIn('model.started', events)

    def test_ack_summary_aborts_without_answering(self):
        roster = {'data': [{'id': 'gpu-rig/test', 'model': 'test:1b',
                            'state': 'ready', 'context_length': 4096,
                            'output_limit': 1024}]}
        turns = [{'prompt': f'log {i}: ' + 'older context ' * 45,
                  'answer': 'ack ' * 125} for i in range(7)]
        calls = []
        def complete(*args):
            calls.append(args)
            return {'choices': [{'message': {'content': 'ACK'}, 'finish_reason': 'stop'}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch('project_agent.fetch_ready_roster', return_value=roster):
                with self.assertRaisesRegex(ValueError, 'lost task state'):
                    run_agent(gateway='http://fake', route='gpu-rig/test',
                              expected_model='test:1b', prompt='What happened?',
                              agent_type='coding', tool_profile='none',
                              context_policy='conversation', prior_turns=turns,
                              journal_root=root, run_id='ack', complete=complete)
            events = [json.loads(line)['type'] for line in
                      (root / 'ack.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertIn('compaction.aborted', events)
        self.assertNotIn('compaction.committed', events)
        self.assertNotIn('model.started', events)

    def test_ready_tokenizer_controls_boundary(self):
        roster = {'data': [{'id': 'gpu-rig/test', 'model': 'test:1b',
                            'state': 'ready', 'context_length': 4096,
                            'output_limit': 1024, 'tokenizer_path': '/tokenize'}]}
        turns = [{'prompt': 'older context ' * 80,
                  'answer': 'acknowledged ' * 80} for _ in range(7)]
        calls = []
        def complete(*args):
            calls.append(args)
            return {'choices': [{'message': {'content': 'done'}, 'finish_reason': 'stop'}]}
        with tempfile.TemporaryDirectory() as tmp:
            with patch('project_agent.fetch_ready_roster', return_value=roster), \
                 patch('project_agent._tokenize_context', return_value=100) as counter:
                receipt = run_agent(gateway='http://fake', route='gpu-rig/test',
                                    expected_model='test:1b', prompt='Continue.',
                                    agent_type='coding', tool_profile='none',
                                    context_policy='conversation', prior_turns=turns,
                                    journal_root=Path(tmp), complete=complete)
        self.assertGreaterEqual(counter.call_count, 2)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(receipt['compaction'])

if __name__ == '__main__':
    unittest.main()
