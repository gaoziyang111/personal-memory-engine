# Demo

## Terminal demo

The checked-in [terminal demo](terminal-demo.txt) is generated from the MCP restart test. It demonstrates:

1. MCP tool discovery.
2. Saving a synthetic memory in one Codex/MCP session.
3. Automatic extraction producing a pending candidate.
4. Restarting the MCP server process.
5. Retrieving the saved memory from a new session.
6. Confirming the persisted active and pending counts.

Run it locally:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
```

The demo uses a temporary directory under the ignored `work/` folder and synthetic content only.

## Recording a GIF

A short GIF can be added at `docs/demo/demo.gif` in a future update.

Suggested capture flow:

- Use ScreenToGif, OBS Studio, or another local screen recorder.
- Record a clean terminal at approximately 1280×720.
- Run the terminal demo command above.
- Keep the recording under 15 seconds.
- Show the save, process restart, retrieval, and final pass line.
- Use synthetic data only; never show `.env`, real memory databases, API keys, or personal information.
- Add the finished GIF to `docs/demo/demo.gif` and link it from both README files.

No fabricated GIF or simulated screenshot is included in this release.
