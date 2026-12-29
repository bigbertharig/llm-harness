# Harness window tools

Gateway imports the Harness catalog and launches the installed Harness MCP client. Only Harness knows about Freefall, the platform adapters and the target window. Each MCP call goes through the authenticated Harness service. The service keeps frame state across one-shot MCP processes. It never accepts a window handle, executable, service URL or raw Freefall command from a model.

## Install

Use an isolated Python 3.12 environment in an operator-controlled directory. Install the [reviewed upstream revision](../UPSTREAM.md) from a separate checkout with `python -m pip install ../freefall`, then install this repository with `python -m pip install ".[window]"`. Run `python -m pip check`. Use that same interpreter for all commands below. Keep the private configuration and grants outside workspaces. On Windows use a directory with a private user ACL.

Run `python -m llm_harness.desktop init --config FILE` once. This creates a private connection file with a random credential and the current interpreter. The default loopback port is 8091. Choose a different free port using `--port` if another service already uses it. Start the service in an interactive desktop session with `python -m llm_harness.desktop serve --config FILE`. Use `status` in place of `serve` to check connectivity. Start it again after signing in or rebooting. This tools-only mode does not start the POSIX run journal, schedule jobs or require a provider account.

Set Gateway's `HARNESS_CONNECTION_FILE` to the absolute path of FILE or use the profile default described in Gateway. The standalone MCP command is `python -I -m llm_harness.tool_client --config FILE`. Gateway additionally supplies the approved name and schema digest pairs. The client checks them against live discovery.

## Choose a scope on the host

On Windows find the decimal handle using `Get-Process -Name rpi-imager | Select-Object Id,MainWindowHandle,MainWindowTitle`. On X11 use `xwininfo` to identify a mapped top-level window. Check the target before granting it.

Run `python -m llm_harness.desktop grant --config FILE --window HANDLE --seconds 180` for viewing. Add `--control` to permit input. The maximum lifetime is ten minutes. Stop immediately with `python -m llm_harness.desktop stop --config FILE`. Replace FILE and HANDLE with local values.

Choose one scope per grant. These examples are view-only and replace the current grant. Only the operator can widen access.

```sh
python -m llm_harness.desktop grant --config FILE --window 123 --window 456
python -m llm_harness.desktop grant --config FILE --region 100 150 640 480
python -m llm_harness.desktop grant --config FILE --desktop
```

Repeat `--window` for up to eight distinct windows. Each client area is captured separately in argument order. Region coordinates are physical virtual-screen pixels (left, top, width, height). Negative origins are valid on secondary monitors. Desktop includes all monitors. Both screen modes include anything visible there, including notifications and overlapping apps. A region limits the click point, but an app may affect other areas. Region typing is disabled. With desktop control on Windows, typing goes to the focused control and a focus change invalidates the frame. Check `status` for the current scope.

A grant applies to every eligible connected client while it lasts. Grant only disposable or non-sensitive windows and close unrelated agent sessions. Images can be sent to a model provider. Never expose passwords, account pages or private documents. Do not grant elevated programs. Revoke before switching users or tasks. An application can perform consequential actions even within one window.

- `window_observe` returns one PNG per view with its dimensions and a single-use frame ID. Multiple windows use a `views` list with numbered slots. Use returned image coordinates even when images were scaled. One action invalidates every sibling frame.
- `window_click` requires that frame and integer image coordinates. Windows posts window messages. X11 sends synthetic button events to the chosen client. Neither moves the system pointer.
- `window_type` sends bounded printable ASCII on Windows. It is absent on X11.
- `window_stop` revokes the grant. Stop is also available from the local CLI.

Each input requires a fresh observation. The service checks the owner, window geometry, image digest and expiry. Delivery is unverified until a subsequent observation confirms the result. Some applications ignore synthetic events. Never retry an uncertain click blindly. Windows requires a visible, non-minimized top-level window. X11 support is experimental and requires a local 24-bit display. Wayland and headless machines are unsupported. No automatic global-input fallback exists.

## Upgrade

Keep local changes here. Fetch upstream independently, review the diff and license, rebuild in an isolated environment, then update the pin and normalized source fingerprint after validation. Run the window service, registry and disposable fixture tests. Review schema changes with `tools/mcp_schema_snapshot.py` and `tools/export_dashboard_tool_catalog.py` before syncing Gateway. No Gateway change is required for an implementation-only update.
