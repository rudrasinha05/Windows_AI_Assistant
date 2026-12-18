# Security Review

## Controls Verified in `src/silvi/security/` & `src/silvi/integrations/`

1. **Credential Storage (`security/secrets.py`)**:
   - `get_gemini_api_key()` resolves keys from `GEMINI_API_KEY` / `GOOGLE_API_KEY` env vars, Windows Credential Manager (`keyring`), or user-local `gemini_key.txt`. No keys are hardcoded in source.
2. **Secret Redaction (`security/secrets.py`, `core/runtime.py`)**:
   - `redact_secrets()` masks `AIza...`, `sk-...`, `ghp_...`, `github_pat_...`, and `api_key`/`token`/`secret`/`password` assignments.
   - `_RedactingFilter` attaches to both `RotatingFileHandler` (`silvi.log`) and console `StreamHandler`.
3. **Permission Guardrails (`security/permissions.py`)**:
   - Three tiers: `READ_ONLY`, `CONTROLLED_INTERACTION`, `SENSITIVE`.
   - Blocks interaction with `SENSITIVE_WINDOW_KEYWORDS` (`password`, `credential`, `windows security`, `user account control`, `bitlocker`, `1password`, `bitwarden`, `lastpass`, `keepass`, `authenticator`, `incognito`, `inprivate`).
   - Blocks `DANGEROUS_COMMAND_PATTERNS` (`rm -rf`, `del /f|s|q`, `rmdir /s`, `format`, `diskpart`, `bcdedit`, `reg delete`, `powershell -enc`, `iex`, `curl | sh`, `git push --force`).
   - Unapproved screenshots (`capture_screenshot(..., authorized=False)`) are denied.
   - Every decision is logged to `~/SILVI-Assistant/logs/audit.jsonl` with secret redaction.
4. **MCP Client Isolation (`integrations/mcp_client.py`)**:
   - Model input cannot add MCP servers; configuration is strictly local.
   - OAuth tokens are encrypted with Windows DPAPI (`win32crypt.CryptUnprotectData`) under `~/SILVI-Assistant/mcp_secrets/<sha256>.bin` with no plaintext fallback.
5. **Repository Hygiene (`.gitignore`)**:
   - Excludes `gemini_key.txt`, `*.dpapi`, `*.key`, `*.pem`, `.env*`, `mcp_secrets/`, `*.db`, `logs/`, `e2e_logs/`, `backups/`, and `BABA_V5/.venv/`.
