# Local Freefall qualification on Windows

The optional `freefall_local` candidate gives a tool-calling client four stdio MCP
tools to operate one disposable native Windows form. The calling model can run
locally or in the cloud. The client must be able to launch a local MCP process
or have an approved bridge to one. This server makes no model calls and receives
no model credentials as arguments. No Gateway or mobile grants are enabled.

## Reproduce from the Harness checkout

Use Python 3.12 in an isolated Windows environment. Inspect the pinned upstream
checkout before installing. Leave the upstream source unchanged.

```powershell
git clone https://github.com/walidboulanouar/freefall.git ../freefall
git -C ../freefall checkout --detach a85dec96ac00fbbd59b36a1f308a3b57c9a1c16a
py -3.12 -m venv ../.ff-env
$python = (Resolve-Path ../.ff-env/Scripts/python.exe).Path
& $python -m pip install ../freefall -r requirements.txt pytest psutil defusedxml
& $python -m pip check
& $python -m pytest -q tests/test_freefall_local.py tests/test_desktop_tools.py tests/test_tool_registry.py
```

Configure the MCP client with the absolute path to that Python interpreter
as its command, and the absolute path to `tools/desktop/freefall_local.py`
followed by `--fixture` as arguments. Append `--images` only to include
fixture PNGs. Use a clean child environment. Keep production credentials out.
The server checks the normalized Python source digest for the tested Windows
wheel on startup. This catches version drift. Obtain source from a trusted
location before installation, since Python imports happen before this check.

## Example acceptance task

Ask the client to enter Harness B1, check Confirmed, verify both and stop.
Use a new process for each run. A typical client sequence is shown below.

| Tool | Arguments | Evidence |
| --- | --- | --- |
| desktop_observe | `{}` | Empty text, unchecked, revision 0 |
| desktop_type | `{"revision":0,"text":"Harness B1"}` | Native field readback, revision 1 |
| desktop_click | `{"revision":1,"target":"confirmed"}` | Checkbox changed from false to true, revision 2 |
| desktop_observe | `{}` | Text and checked state, optional 320 by 112 PNG with SHA-256 |
| desktop_stop | `{}` | Stops further observations and actions in this process |

The provider uses the unmodified Freefall command parser, executor, event
planner and kill switch. A Harness backend translates the resulting events
to messages for its own hidden Edit and Button controls. It reads native
control state after each action. Images come from painting those controls
into a bitmap. The physical screen, global input, clipboard and other apps
are outside this test. The upstream voice agent and Rust client do not run.

A session allows 32 mutations within 180 seconds, 120 printable ASCII
characters in total and a two-second cooperative action timeout. Stale
revisions, extra arguments, raw commands, target changes and model overrides
are refused. Stop is permanent. An uncertain outcome also stops the session.
Close the client process for a hard stop if a native call hangs.

## What remains

Run the same task with an actual local model and a cloud model using the same
schemas and compare observed state, tool calls and latency. Before extending
the provider to real apps, implement explicit operator consent, verified
target identity, focus checks, a host emergency stop and a separate watchdog.
Keep live access disabled until those checks pass. Windows discovery can
read the Harness registry without POSIX locks. The durable journal and child
execution still require POSIX locking.
