"""Authenticated optional HTTP transport for the Harness-owned run contract."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from harness_core.run_api import RunAPI, SCHEMA
from project_agent import (WORKSPACE_JOB_TOOL_DEFINITION, run_agent,
                           resume_delayed_job)


def handler(api, token, tools=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self): self.dispatch()
        def do_POST(self): self.dispatch()
        def dispatch(self):
            if not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + token):
                return self.reply(401, {'schema': SCHEMA, 'error': 'unauthorized'})
            path = urlsplit(self.path)
            parts = path.path.strip('/').split('/')
            try:
                body = {}
                if self.command == 'POST':
                    size = int(self.headers.get('Content-Length','0'))
                    if not 0 < size <= 200000:
                        raise ValueError('request must be 1..200000 bytes')
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict) or body.get('schema') != SCHEMA:
                        raise ValueError('unsupported request schema')
                if parts == ['v1','capabilities'] and self.command == 'GET':
                    result = tools.capabilities() if tools else {'schema': SCHEMA, 'operations': []}
                    if api is not None:
                        result['operations'].extend(['submit','status','events','input','cancel','resume'])
                        result['restart_policy'] = 'reconciliation_required_for_interrupted_dispatch'
                elif tools and parts == ['v1','tools','list'] and self.command == 'GET':
                    result = {'schema': SCHEMA, 'tools': tools.definitions()}
                elif tools and parts == ['v1','tools','call'] and self.command == 'POST':
                    try:
                        result = {'schema': SCHEMA, 'result': tools.call(body)}
                    except Exception:
                        return self.reply(409, {'schema': SCHEMA, 'error': 'tool_refused'})
                elif api is None:
                    return self.reply(404, {'schema': SCHEMA, 'error': 'operation_unavailable'})
                elif parts == ['v1','runs'] and self.command == 'POST':
                    result = api.submit(body)
                    result = api.resume(result['run_id'])
                elif len(parts) in (3,4) and parts[:2] == ['v1','runs']:
                    run_id = parts[2]
                    action = parts[3] if len(parts) == 4 else 'status'
                    if action == 'status' and self.command == 'GET': result = api.status(run_id)
                    elif action == 'events' and self.command == 'GET': result = api.events(run_id, int(parse_qs(path.query).get('after', ['-1'])[0]))
                    elif action == 'input' and self.command == 'POST': result = api.input(run_id, body)
                    elif action == 'cancel' and self.command == 'POST': result = api.cancel(run_id)
                    elif action == 'resume' and self.command == 'POST': result = api.resume(run_id)
                    else: raise ValueError('unsupported operation')
                else:
                    return self.reply(404, {'schema': SCHEMA, 'error': 'not_found'})
                self.reply(200, result)
            except (ValueError, KeyError, TypeError) as exc:
                self.reply(409, {'schema': SCHEMA, 'error': 'refused', 'message': str(exc)})
        def reply(self, status, result):
            payload = json.dumps(result).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(payload)))
            self.end_headers(); self.wfile.write(payload)
    return Handler


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8091)
    args = parser.parse_args()
    token = os.environ.get('HARNESS_SERVICE_TOKEN')
    if not token:
        parser.error('HARNESS_SERVICE_TOKEN is required')
    config = json.loads(args.config.read_text())
    if config.get('workspace_root'):
        config['workspace_root'] = Path(config['workspace_root']).resolve(strict=True)
    coding = config.pop('workspace_coding', None)
    if coding is not None:
        if not isinstance(coding, dict) or not config.get('allowed_workspace_roots'):
            parser.error('workspace_coding requires a configured workspace allowlist')
        from workspace_coding_mcp import TOOLS as CODING_TOOLS
        command = [sys.executable, '-m', 'workspace_coding_mcp',
                   '--root', '{workspace_root}']
        if coding.get('checks_file'):
            command.extend(['--checks', str(Path(coding['checks_file']).resolve(strict=True))])
        definitions = [*CODING_TOOLS]
        if coding.get('jobs_file'):
            jobs_file = Path(coding['jobs_file']).resolve(strict=True)
            config['delayed_jobs'] = json.loads(jobs_file.read_text())
            definitions.append(WORKSPACE_JOB_TOOL_DEFINITION)
        config.setdefault('allowed_profiles', ['none']).append('workspace_coding')
        config.setdefault('tool_servers', {})['workspace_coding'] = {
            'name': 'workspace_coding',
            'tools': [item['name'] for item in definitions],
            'definitions': definitions,
            'command': command,
        }
    args.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (args.state / 'service.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        api = RunAPI(args.state, run_agent, config,
                     recovery_engine=resume_delayed_job)
        ThreadingHTTPServer((args.bind,args.port),handler(api,token)).serve_forever()

if __name__ == '__main__': main()
