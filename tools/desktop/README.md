# Local desktop tool library

See [Local Freefall qualification](FREEFALL.md) for the separate Windows test form and model-independent MCP tools.

Seven host-selected operations share a stdio MCP server. They are candidates in the Harness registry. Nothing runs in the background. The dashboard, mobile client and cloud adapters have no new grants.

## Design rule

Combine steps when they use the same target and permissions and when a deterministic check can explain the answer. Preserve the observations behind the conclusion. Keep side effects separate from inspection. Never launch an app as a side effect of reading its state.

| Tool | Operator selection | What one call returns |
|---|---|---|
| launch_approved_app | --launch with an absolute trusted Windows GUI executable | Process ID and whether this server already requested it. No arguments, shell or automatic relaunch. Process creation does not establish readiness. |
| capture_bound_window | --window with a decimal top-level HWND and --artifacts | A local PNG, dimensions, SHA-256 and a uniform-image warning. Checks foreground, visibility and process identity before and after capture. |
| compare_browser_views | --url and --artifacts, optional repeated --button labels | Two viewport images, overflow, missing buttons, HTTP and script failures, and controls lost at phone width. |
| inspect_solidworks | --solidworks | Active document type, revision, unsaved state and counts of total, top-level, nested and suppressed assembly instances. Attaches through COM and never saves. |
| inspect_geolibre_menu | --geolibre | Temporarily opens Processing, reads menu entries and checks restoration. Use only when the window is in front and idle. If interrupted, check the menu before retrying. |
| check_vector_layer | --layer with WGS84 GeoJSON, optional --qgis-python with the installed QGIS Python launcher | GeoLibre centroids with named coordinates, bounds, feature count, input hash and optional QGIS geometry validity and agreement on count and extent. QGIS does not independently verify centroids. |
| inspect_3mf | --model with a local .3mf path | Reads one model XML entry in memory and reports units, objects, mesh and triangle counts, build items, transforms and unresolved local references. No archive extraction or repair. |

## Local use

Start the server on the machine that owns the resources. Use Python 3.12 and install only the dependencies for the selected operations. Browser tests used Playwright with Edge. Window capture needs pywin32, psutil and Pillow 12.1 or newer. CAD and GeoLibre UI need pywin32. Vector checks use the installed GeoLibre Desktop vector_ops module, GeoPandas, Shapely and optionally QGIS. The 3MF reader uses defusedxml.

```powershell
python desktop_tools.py --solidworks
python desktop_tools.py --url http://127.0.0.1:3000 --button Export --artifacts .\evidence
python desktop_tools.py --layer parcels.geojson --qgis-python "C:\Program Files\QGIS 3.44.12\bin\python-qgis-ltr.bat"
```

Each line starts a separate server. Combine flags to offer multiple tools to a single task. With no flags, discovery returns no tools. The host supplies trusted inputs. The model sends an empty arguments object. A local stdio client can issue these requests, one per line.

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"local","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"inspect_solidworks","arguments":{}}}
```

Select trusted targets. Window binding scopes the window, not the document shown in that window. SOLIDWORKS reads the active document at call time. A server may start its selected application once per process. Do not expose command interpreters as applications. PNG files remain in the operator-selected directory. Only --images adds JPEG previews to MCP responses. Treat previews and labels as potentially sensitive.

Browser checks use fresh contexts and two viewport widths. They block cross-origin resources, redirects, writes, WebSockets and service workers. They are intended for controlled test pages. External assets may be blocked and layouts may differ from a signed-in browser. This check is a sample at page load, not a full network sandbox or mobile emulator. Capture and visual interpretation are separate capabilities.

GeoLibre engine discovery uses the tested Windows installation layout. Input is limited to 100 valid polygons or multipolygons and 2 MB. Use local, non-wrapping WGS84 layers. The 3MF check accepts one model member up to 12 MB and does not certify printability.

## Verification and reuse

Run python verify_local.py for the disposable browser and Windows fixtures. It creates a loopback test page with one hidden button, a missing image and 310 pixels of phone overflow. The native fixture uses its own test window. When the OS keeps it in the background, the test verifies refusal first and simulates the foreground predicate only for the synthetic capture. In Harness, run python tools/run_test_suite.py local_tools catalog_routing.

Qwen4 35B A3B on December 17 selected one operation each for CAD counts, browser comparison, two-engine geometry checks and a deliberately broken 3MF reference. The first test launcher supplied an invalid QGIS path. All four prompts passed after correcting it. This small run used structured observations and did not evaluate a vision model. Application launch was unit-tested with a simulated process. GeoLibre menu control was tested in the earlier desktop pilot.

Use the official Railway and Cloudflare connections already defined in Harness for service queries. DaedalMap remains a separately discovered custom connector. A future map workflow could pass a known location through that connector and check the resulting geometry locally, with explicit permission for the outbound request. A local file check never sends coordinates to a remote service.
