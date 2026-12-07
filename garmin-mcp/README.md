# garmin-mcp

A read-only [MCP](https://modelcontextprotocol.io) server for **your own** Garmin Connect data,
built with [FastMCP](https://gofastmcp.com) and
[`garminconnect`](https://github.com/cyberjunky/python-garminconnect). Run it locally for
Claude Desktop / Claude Code, or deploy it and add it to claude.ai as a custom connector,
behind GitHub OAuth and an allow-list of your GitHub account.

> **Unofficial API.** Garmin offers no personal API; this uses the same endpoints as the
> Garmin Connect app. Garmin changed its login in March 2026 and broke older libraries,
> and it may break this one again. Pin versions and expect to update occasionally.

## Tools

All tools are read-only. Long per-minute series are removed so responses fit in context.

| Tool | Data |
| --- | --- |
| `daily_summary` | steps, calories, intensity minutes, resting HR, stress, Body Battery |
| `sleep` | stages, sleep score, SpO2, respiration |
| `hrv` | overnight HRV, weekly average, baseline, status |
| `heart_rate`, `stress` | daily HR and stress summaries |
| `body_battery`, `daily_steps`, `body_composition` | date ranges (≤ 92 days) |
| `training_readiness`, `training_status`, `max_metrics` | readiness, load, VO2 max |
| `list_activities`, `activity_details` | activities with headline metrics; laps/splits |
| `race_predictions`, `personal_records` | predicted race times and PRs |

## 1. Create Garmin tokens (on your own machine)

```bash
pip install git+https://github.com/<you>/garmin-mcp
garmin-mcp-login            # prompts for email, password and MFA code
```

Tokens are written to `~/.garminconnect` with `0600` permissions. Your password is not
saved, and the server never sees it. Add `--print` to also print a base64 blob for a
secret store.

## 2a. Local use (stdio): simplest and most private

The server runs on your machine and nothing is exposed to the network.

`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "garmin": { "command": "garmin-mcp" }
  }
}
```

Claude Code: `claude mcp add garmin -- garmin-mcp`

## 2b. Remote use: claude.ai custom connector (web, desktop and mobile)

```
claude.ai ──MCP OAuth 2.1 + DCR──▶ garmin-mcp (/mcp) ──▶ GitHub login (identity only)
                                         │ allow-list check on every request
                                         └──▶ Garmin Connect (stored tokens)
```

1. **GitHub OAuth App** (GitHub › Settings › Developer settings › OAuth Apps › New).
   Homepage `https://<your-host>`, callback `https://<your-host>/auth/callback`.
2. **Your GitHub user ID**: `curl -s https://api.github.com/users/<login> | jq .id`.
3. **Deploy.** For Fly.io (any container host with a persistent volume and HTTPS works):

   ```bash
   fly launch --no-deploy --copy-config      # set app name + BASE_URL in fly.toml
   fly volumes create garmin_data --size 1
   fly secrets set \
     GITHUB_CLIENT_ID=... GITHUB_CLIENT_SECRET=... \
     ALLOWED_GITHUB_USER_IDS=<your id> \
     JWT_SIGNING_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))") \
     GARMIN_TOKENS_B64=<output of garmin-mcp-login --print>
   fly deploy
   ```

   On first boot, `GARMIN_TOKENS_B64` is written to the volume. After that, the copy on
   the volume is used because Garmin rotates refresh tokens, so you can remove the secret.
4. **Connect.** In claude.ai, go to Settings › Connectors › Add custom connector and enter
   `https://<your-host>/mcp`. Sign in with GitHub when asked.

See `.env.example` for every setting. A `Dockerfile` is included for other hosts.

### Security model

- **Authentication:** Claude's connector flow uses MCP OAuth with dynamic client
  registration. FastMCP's OAuth proxy bridges it to GitHub, requesting only `read:user`.
- **Authorization:** every call is checked against `ALLOWED_GITHUB_USER_IDS` /
  `ALLOWED_GITHUB_LOGINS`. The server refuses to start in HTTP mode without OAuth config
  and an allow-list. Without the allow-list, any GitHub user could read your data.
- **Redirects:** authorization codes go only to Claude's callback URLs.
- **Secrets:** Garmin tokens live on a private volume (`0700`/`0600`). OAuth client
  registrations are Fernet-encrypted at rest. Nothing secret is logged.
- **Blast radius:** read-only tools only, and date ranges are capped.
- **Residual risk:** whoever controls the allow-listed GitHub account (or the host) can
  read your health data, so use 2FA on GitHub. The Garmin refresh token gives full
  account access; if it leaks, change your Garmin password to revoke it.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q && ruff check src tests
# local HTTP without auth (bound to 127.0.0.1 only):
ALLOW_UNAUTHENTICATED=1 garmin-mcp --transport http
```
