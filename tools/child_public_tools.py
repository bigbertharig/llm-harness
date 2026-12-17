"""Small stdlib bridge for public MCP tools used by bounded local children."""

import hashlib
import json
import queue
import re
import subprocess
import threading
import time

MAX_MCP_LINE_CHARS = 131_072


def reviewed_definitions(server, rows, names):
    """Bind each requested name to exactly one live schema and its reviewed digest."""
    selected = [row for row in rows if isinstance(row, dict) and row.get('name') in names]
    if len(selected) != len(names) or {row['name'] for row in selected} != set(names):
        raise ValueError('allowlisted tool is not advertised exactly once by its MCP server')
    catalog = server.get('reviewed_catalog')
    if catalog is not None:
        snapshot = json.loads(catalog.read_text())
        if snapshot.get('schema_version') != 1:
            raise ValueError('unsupported Harness tool catalog')
        entry = snapshot['servers'][server['name']]
        approved = {row['name']: row['input_schema_sha256'] for row in entry['tools']
                    if row['approval'] == 'automatic'}
        for row in selected:
            encoded = json.dumps(row.get('inputSchema'), sort_keys=True, separators=(',', ':')).encode()
            if hashlib.sha256(encoded).hexdigest() != approved.get(row['name']):
                raise ValueError(f"unreviewed MCP schema for {server['name']}.{row['name']}")
    return selected


def discover_tools(server, timeout=15):
    """Return advertised definitions for an allowlisted stdio server."""
    if not isinstance(server, dict) or not isinstance(server.get('tools'), list):
        raise ValueError('tool server allowlist is invalid')
    proc = subprocess.Popen(server['command'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, bufsize=1)
    received = queue.Queue()

    def reader():
        while line := proc.stdout.readline(MAX_MCP_LINE_CHARS + 1):
            if len(line) > MAX_MCP_LINE_CHARS or not line.endswith('\n'):
                received.put(RuntimeError('public MCP response exceeded its line limit'))
                break
            try:
                received.put(json.loads(line))
            except ValueError:
                continue
        received.put(None)

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.monotonic() + timeout

    def request(ident, method, params=None):
        packet = {'jsonrpc': '2.0', 'id': ident, 'method': method}
        if params is not None:
            packet['params'] = params
        proc.stdin.write(json.dumps(packet) + '\n')
        proc.stdin.flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('public MCP discovery timed out')
            reply = received.get(timeout=remaining)
            if reply is None:
                raise RuntimeError('public MCP server exited')
            if isinstance(reply, Exception):
                raise reply
            if reply.get('id') == ident:
                if 'error' in reply:
                    raise RuntimeError('public MCP server returned an error')
                return reply.get('result') or {}

    try:
        request(1, 'initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                  'clientInfo': {'name': 'harness-agent', 'version': '1'}})
        proc.stdin.write(json.dumps({'jsonrpc': '2.0',
                                     'method': 'notifications/initialized'}) + '\n')
        proc.stdin.flush()
        rows = request(2, 'tools/list').get('tools') or []
        return reviewed_definitions(server, rows, server['tools'])
    finally:
        if proc.poll() is None:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=3)
        proc.stdout.close()


def parse_requests(answer, server, targets, max_calls=4):
    """Return a bounded leading XML batch, or one request in another accepted dialect."""
    if type(max_calls) is not int or max_calls < 1:
        raise ValueError('max_calls must be a positive integer')
    raw = answer.strip() if isinstance(answer, str) else ''
    calls = []
    while raw.startswith('<') and len(calls) < max_calls:
        match = re.match(r'^<([A-Za-z_][A-Za-z0-9_]*)>\s*(.*?)\s*</\1>', raw, re.S)
        if not match:
            break
        request = parse_request(match.group(0), server, targets)
        if request is None:
            return []
        calls.append(request)
        raw = raw[match.end():].lstrip()
    if calls:
        return calls
    # Some local models emit a whitespace-separated sequence of complete JSON
    # request objects. Decode the whole response strictly and keep the same
    # per-turn bound used for XML batches; prose or malformed trailing bytes
    # invalidate the sequence.
    decoder = json.JSONDecoder()
    position = 0
    while position < len(raw) and len(calls) < max_calls:
        while position < len(raw) and raw[position].isspace():
            position += 1
        if position >= len(raw):
            break
        try:
            packet, end = decoder.raw_decode(raw, position)
        except ValueError:
            calls = []
            break
        request = parse_request(json.dumps(packet), server, targets)
        if request is None:
            calls = []
            break
        calls.append(request)
        position = end
    if calls and (len(calls) == max_calls or not raw[position:].strip()):
        return calls
    request = parse_request(answer, server, targets)
    return [request] if request else []


def parse_request(answer, server, targets):
    raw = answer.strip()
    if raw.startswith('```json\n') and raw.endswith('\n```'):
        raw = raw[8:-4].strip()
    if len(raw) > 16000:
        return None
    try:
        packet = json.loads(raw)
    except (TypeError, ValueError):
        # Nemotron commonly emits an XML-shaped tool envelope even when asked
        # for JSON. Accept one complete leading call only; the allowlist and
        # MCP server still validate the tool and arguments before dispatch.
        xml = re.match(r'^<([A-Za-z_][A-Za-z0-9_]*)>\s*(.*?)\s*</\1>', raw, re.S)
        if xml:
            allowed_names = {'mcp__' + server['name'] + '__' + name: name for name in targets}
            name = allowed_names.get(xml.group(1)) or (xml.group(1) if xml.group(1) in targets else None)
            if not name:
                return None
            body, arguments, position = xml.group(2), {}, 0
            field = re.compile(r'\s*<([A-Za-z_][A-Za-z0-9_]*)>([^<]*)</\1>')
            while position < len(body):
                if not body[position:].strip():
                    break
                match = field.match(body, position)
                if not match or match.group(1) in arguments or '&' in match.group(2):
                    return None
                value = match.group(2).strip()
                try:
                    decoded = json.loads(value)
                except ValueError:
                    decoded = value
                if isinstance(decoded, (dict, list)):
                    return None
                arguments[match.group(1)] = decoded
                position = match.end()
            return (name, arguments)
        # Some local models emit conventional function syntax instead of the
        # requested JSON envelope. Accept it only when the entire response is
        # one or more allowlisted calls, then execute the first and feed its
        # result back before considering another call.
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        calls = []
        for line in lines:
            match = re.fullmatch(r'([A-Za-z_][A-Za-z0-9_]*)\s*\((\{.*\})\)\s*;?', line)
            if not match:
                return None
            try:
                arguments = json.loads(match.group(2))
            except ValueError:
                return None
            if not isinstance(arguments, dict):
                return None
            calls.append((match.group(1), arguments))
        if not calls:
            return None
        allowed_names = {'mcp__' + server['name'] + '__' + name: name for name in targets}
        normalized = [(allowed_names.get(name) or (name if name in targets else None), arguments)
                      for name, arguments in calls]
        return normalized[0] if all(name for name, _ in normalized) else None
    if not isinstance(packet, dict):
        return None
    allowed = {'mcp__' + server['name'] + '__' + name: name for name in targets}
    if set(packet) in ({'name', 'arguments'}, {'tool', 'arguments'}):
        raw_name, arguments = packet.get('name', packet.get('tool')), packet['arguments']
    elif len(packet) == 1:
        raw_name, arguments = next(iter(packet.items()))
    else:
        return None
    if not isinstance(raw_name, str) or not isinstance(arguments, dict):
        return None
    name = allowed.get(raw_name) or (raw_name if raw_name in targets else None)
    return (name, arguments) if name else None


def call_tool(server, tool, arguments, timeout=30):
    """Discover and call one allowlisted stdio tool; the MCP server validates arguments."""
    if tool not in server['tools'] or not isinstance(arguments, dict):
        raise ValueError('public tool is not allowed')
    proc = subprocess.Popen(server['command'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, bufsize=1)
    received = queue.Queue()

    def reader():
        while line := proc.stdout.readline(MAX_MCP_LINE_CHARS + 1):
            if len(line) > MAX_MCP_LINE_CHARS or not line.endswith('\n'):
                received.put(RuntimeError('public MCP response exceeded its line limit'))
                break
            try:
                received.put(json.loads(line))
            except ValueError:
                continue
        received.put(None)

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.monotonic() + timeout

    def request(ident, method, params=None):
        packet = {'jsonrpc': '2.0', 'id': ident, 'method': method}
        if params is not None:
            packet['params'] = params
        proc.stdin.write(json.dumps(packet) + '\n')
        proc.stdin.flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('public MCP tool timed out')
            try:
                reply = received.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError('public MCP tool timed out') from exc
            if reply is None:
                raise RuntimeError('public MCP server exited')
            if isinstance(reply, Exception):
                raise reply
            if reply.get('id') == ident:
                if 'error' in reply:
                    raise RuntimeError('public MCP server returned an error')
                return reply.get('result') or {}

    try:
        request(1, 'initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                  'clientInfo': {'name': 'harness-child-bridge', 'version': '1'}})
        proc.stdin.write(json.dumps({'jsonrpc': '2.0',
                                     'method': 'notifications/initialized'}) + '\n')
        proc.stdin.flush()
        listed = request(2, 'tools/list')
        reviewed_definitions(server, listed.get('tools', []), [tool])
        return request(3, 'tools/call', {'name': tool, 'arguments': arguments})
    finally:
        if proc.poll() is None:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=3)
        proc.stdout.close()
