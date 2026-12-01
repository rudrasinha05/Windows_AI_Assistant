# BABA V5 MCP and Zomato

Implemented in the existing project. No paid service was added. Audio, wake words,
HUD placement, Hermes jobs and Claude/Codex setup remain on their existing paths.
Conversation now has a **Send to BABA** text box using the same Gemini Live session/tools.
Restart BABA after updating. The microphone can stay muted while using text.

## Verified official service (1 December 2026)

- Official documentation: https://github.com/Zomato/mcp-server-manifest
- Official endpoint: https://mcp-server.zomato.com/mcp
- Personal developer access application: https://forms.eternal.com/form/ja8hap2tpm/
- Unauthenticated initialize returned HTTP 401. OAuth metadata returned HTTP 200,
  S256 PKCE, authorization_code and refresh_token; /authorize, /token and /register
  on mcp-server.zomato.com. No real tool was executed.
- Zomato documents restricted OAuth redirect URIs and personal developer access.
  BABA's default redirect **http://127.0.0.1:8765/callback** is not in its published
  allowlist. Request approval for this personal client/redirect first. Do not
  impersonate Claude, ChatGPT or VS Code, copy their tokens, or bypass restrictions.
- Tool **input schemas are not published in the official README**. BABA obtains
  actual schemas through authenticated `tools/list` and validates every call.
  Live schema validation and restaurant/menu results remain pending approved login.

## Authentication steps (user involvement)

Open PowerShell in this existing BABA_V5 folder, after Zomato approves your client:

```powershell
.\.venv\Scripts\python.exe -m baba5.mcp_setup status zomato
.\.venv\Scripts\python.exe -m baba5.mcp_setup login zomato
.\.venv\Scripts\python.exe -m baba5.mcp_setup tools zomato
```

Login opens the official authorization page; enter OTP only there. The local
callback checks state; the official MCP SDK manages PKCE and token refresh.
If Zomato supplies a pre-registered client instead of dynamic registration,
that client information must be installed through a local secure flow before login;
do not paste client secrets into chat. This provider-specific step is not yet verified.
No browser opens from a voice request. Authentication failures return a setup hint.

Tokens and OAuth client information use Windows DPAPI current-user encryption in
`%USERPROFILE%\BABA-Assistant\mcp_secrets\`, bound to each endpoint. There is no
plaintext fallback, token in a URL, or token in model tool arguments. Use:

```powershell
.\.venv\Scripts\python.exe -m baba5.mcp_setup logout zomato
```

This removes local credentials; service-side revocation is separate.

## Configuring other MCP servers

Optional `%USERPROFILE%\BABA-Assistant\mcp_servers.json` (or under BABA5_HOME).
Absent config uses the official Zomato server. Example:

```json
{
  "servers": {
    "zomato": {
      "enabled": true,
      "transport": "http",
      "url": "https://mcp-server.zomato.com/mcp",
      "auth": "oauth",
      "redirect_uri": "http://127.0.0.1:8765/callback"
    },
    "local": {
      "transport": "stdio",
      "command": "C:\\path\\to\\python.exe",
      "args": ["C:\\path\\to\\trusted_server.py"],
      "read_tools": ["search"]
    }
  }
}
```

Supported tool transports: Streamable HTTP (`http`), SSE (`sse`), local stdio.
Remote URLs require HTTPS; loopback HTTP is allowed. HTTP auth supports OAuth or
none. Only configure trusted servers/commands: stdio executes local software.
Only names explicitly in `read_tools` bypass confirmation for generic servers;
remote readOnlyHint annotations never grant permission. Zomato uses a fixed local
read allowlist. Model requests cannot configure a server or supply credentials.
MCP resources/prompts/sampling are not exposed by this tools integration.

## Orders and payments

Every non-allowlisted tool (including cart creation and checkout) requires the
desktop's separate local dialog. The user must type **CONFIRM** for that exact
request. The dialog defaults to no approval, expires after 90 seconds, and cannot
be approved by a model tool or spoken yes. Review items, quantity, final total,
delivery address and fees in Zomato before authorizing checkout; cancel if details
are missing. The UI displays the full tool request, not a fabricated order summary.
Do not authorize orders based only on a cart ID. Payment QR/binary output is not
automatically rendered or opened; use the official service to inspect it.

Console voice mode has no approval UI and therefore cannot authorize writes.
Calls are serialized, bounded and never automatically replayed. A timeout after
dispatch can mean an unknown remote outcome: check order history before retrying.
Disconnect/cancellation invalidates outstanding approval. No approval survives restart.
MCP arguments/results are omitted from BABA tool logs; ordinary conversation text
still follows BABA's existing transcript logging. Do not dictate secrets into chat.

## Safe verification and disable/rollback

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_mcp.py -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
```

New tests use mocks/local MCP echo only, fake DPAPI credentials and mocked Gemini;
they do not place orders, open microphones or call paid models. Live voice/audio
quality and authenticated Zomato browsing need a user-driven smoke test after login.

Set `enabled: false` for Zomato (or `servers: {}` for all) and restart to disable.
Original changed files were saved in `mcp_backup_<timestamp>` inside this existing
project. To roll back, stop BABA and restore those files; new MCP modules can remain
unused. This directory has no project-local Git history; the ancestor user-home
repository is empty/untracked and was not staged, committed or modified.

## Recorded verification — 1 December 2026

- Full suite: `python -m unittest discover -s tests -q` — **87 run, 83 passed,
  4 skipped**, exit 0, 28.712 seconds. Includes 30 new MCP/client/UI tests.
- Local real SDK transports: HTTP, SSE and stdio echo calls passed. No Zomato
  `tools/call` was sent. Authentication callback rejects wrong state and reuse.
- Actual Windows DPAPI encryption/decryption of fake credentials passed.
- Offscreen Qt checks: blank approval denied, exact CONFIRM accepted, expired
  dialog closed, remote text rendered literally, chat input goes to Gemini path.
- All baba5 Python modules parse. Gemini configuration validates with installed SDK.
- Zomato status: credential_saved=false. Actual authenticated tool schemas and
  restaurant/menu results are **not yet verified**. No microphone/Gemini live
  session was opened during this work; no paid model request or real order was made.
- Existing Windows test fixtures were corrected to launch their fake Claude through
  Python with UTF-8 and decode Git output as UTF-8. An existing reference-list speech
  failure was fixed in claude_brain.py: source URLs stay in text, not spoken output.
- `pip check` still reports two pre-existing CPU `onnxruntime` package requirements
  (faster-whisper/kokoro-onnx). Existing `onnxruntime-gpu==1.26.0` imports successfully
  and advertises CUDA, TensorRT and CPU providers; no replacement was installed.
  The suite also emits existing unclosed SQLite ResourceWarnings from AGO fixtures.

New files: baba5/mcp_client.py, baba5/mcp_setup.py, tests/test_mcp.py,
tests/test_mcp_ui.py and this guide. Original modified files are in
`mcp_backup_20261201_195558`. No Git staging/commit was performed.

## Apps & Connections page

Restart BABA, then open Apps & Connections from the dashboard sidebar or tray menu.
All / Apps / Plugins / MCPs filters show BABA's own integrations. Gemini status
comes from the live session; Hermes/Claude/Codex detection does not imply login.
There is no BABA plugin loader yet, so the Plugins view explains that limitation.
MCP Test connection performs discovery only. Successful verification expires after
2 minutes; saved credentials alone never count as Connected. Sign in runs the
existing OAuth flow in a hidden helper with browser login and cancellation.
Enable/Disable changes the existing local MCP configuration. Disable cancels active
BABA MCP requests for that server. Disconnect also removes its BABA credentials;
it cannot revoke a remote account or recall a request already sent. CONFIRM remains
required for service changes. No new paid service or real order was used.

Verification: full suite 95 run, 91 passed, 4 skipped (36.931s). After final refresh
and filter redraw refinements, all 8 connection tests passed again. Offscreen page
render inspected. Live Zomato sign-in still requires user/provider involvement.
Original changed files: connections_backup_20261201_215810. Restore its files with
BABA stopped to roll back this page; new connections.py/test_connections.py may
remain unused. No Git staging or commit was performed.
