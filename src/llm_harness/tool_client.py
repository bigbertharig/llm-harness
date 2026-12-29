"""Stdio MCP transport for the authenticated local Harness tools API."""

import argparse
import hashlib
from http.client import HTTPConnection
import sys
import json
from pathlib import Path

SCHEMA = "harness-control/1"


def connect(config, operation, body=None):
    c = HTTPConnection("127.0.0.1", config["port"], timeout=8)
    try:
        c.request(
            "POST" if body else "GET",
            "/v1/" + operation,
            json.dumps(body) if body else None,
            {
                "Authorization": "Bearer " + config["token"],
                "Content-Type": "application/json",
            },
        )
        r = c.getresponse()
        result = json.loads(r.read(6000000))
        if r.status != 200 or result.get("schema") != SCHEMA:
            raise ValueError("Harness refused request")
        return result
    finally:
        c.close()


def mcp(config, approved=None):
    for line in sys.stdin:
        packet = json.loads(line)
        if "id" not in packet:
            continue
        response = dict(jsonrpc="2.0", id=packet["id"])
        method = packet.get("method")
        try:
            if method == "initialize":
                result = dict(
                    protocolVersion="2025-06-18",
                    capabilities=dict(tools={}),
                    serverInfo=dict(name="harness-tools", version="1.0"),
                )
            elif method in ("tools/list", "tools/call"):
                tools = connect(config, "tools/list")["tools"]
                if approved is not None:
                    tools = [
                        t
                        for t in tools
                        if approved.get(t["name"])
                        == hashlib.sha256(
                            json.dumps(
                                t["inputSchema"], sort_keys=True, separators=(",", ":")
                            ).encode()
                        ).hexdigest()
                    ]
                if method == "tools/list":
                    response["result"] = dict(tools=tools)
                    print(json.dumps(response), flush=True)
                    continue
                params = packet["params"]
                if params["name"] not in {t["name"] for t in tools}:
                    raise ValueError()
                data = connect(
                    config,
                    "tools/call",
                    dict(
                        schema=SCHEMA,
                        name=params["name"],
                        arguments=params.get("arguments", {}),
                    ),
                )["result"]
                views = data.get("views", [data])
                images = [v.pop("png", None) for v in views]
                content = [dict(type="text", text=json.dumps(data))]
                for view, image in zip(views, images):
                    if image:
                        if len(views) > 1:
                            content.append(
                                dict(
                                    type="text",
                                    text=f"Image {view['slot']} frame {view['frame']}",
                                )
                            )
                        content.append(
                            dict(type="image", data=image, mimeType="image/png")
                        )
                result = dict(content=content, structuredContent=data, isError=False)
            elif method == "ping":
                result = {}
            else:
                raise ValueError()
            response["result"] = result
        except (ValueError, OSError, KeyError, TypeError):
            response["result"] = dict(
                isError=True,
                content=[
                    dict(
                        type="text",
                        text="Unavailable or refused. Check the local window grant and observe again. Do not replay input blindly.",
                    )
                ],
            )
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--approved", nargs="*")
    args = parser.parse_args()
    mcp(
        json.loads(args.config.read_text()),
        None
        if args.approved is None
        else dict(item.split("=", 1) for item in args.approved),
    )
