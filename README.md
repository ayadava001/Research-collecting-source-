# Research Source Agent

An approval-first agent that discovers public research/content opportunities, prepares truthful outreach and sample work with NVIDIA NIM, and sends email through your Gmail only after you approve it.

**Deployment choice:** this project uses an **Oracle Cloud Infrastructure (OCI) Always Free VM** for a persistent agent. Telegram long polling means the VM does **not** need a webhook, public inbound port, or domain. Cloudflare Workers is a different serverless option with its own free-tier limits; it is not required here.

## What it does

1. Fetches configured public JSON or RSS/Atom job/opportunity feeds.
2. Filters listings using research, writing, editing, fact-checking, SEO, and related keywords.
3. Saves deduplicated leads in SQLite.
4. Uses **`moonshotai/kimi-k3.1-pro`** through NVIDIA's hosted NIM API to prepare:
   - a personalized email draft;
   - an original, clearly labeled research/content sample;
   - optional, non-binding scope/timeline/price discussion options.
5. Shows the draft and sample to you in Telegram or the CLI.
6. Sends through Gmail **only** after an explicit owner approval. The reviewed sample is appended to the email and labeled as a sample, not client work.

The agent does not read your inbox, invent contact details, claim fake experience, or automatically send outreach. Automatic scheduling controls **discovery only**.

## Architecture

```text
Public JSON/RSS feeds
        |
        v
   Discovery + keyword filter
        |
        v
      SQLite leads
        ^       |
        |       +---- scheduled discovery (never sends)
        |
Telegram owner commands
        |
        v
 NVIDIA NIM: moonshotai/kimi-k3.1-pro
        |
        v
 Draft + sample + optional terms
        |
        v
 Owner reviews and approves
        |
        v
 Gmail API (send-only OAuth scope)
```

## Requirements

- Python **3.10+**; the runtime uses only the Python standard library.
- A Telegram bot token from `@BotFather`.
- Your numeric Telegram chat ID in `TELEGRAM_ALLOWED_CHAT_IDS`.
- An NVIDIA API key with access to `moonshotai/kimi-k3.1-pro`.
- A Google Cloud OAuth client and the Gmail API enabled for Gmail sending.
- An OCI account/VM for the persistent deployment; see [the Oracle guide](docs/ORACLE_DEPLOY.md).

The NVIDIA catalog endpoint is:

```text
POST https://integrate.api.nvidia.com/v1/chat/completions
Model: moonshotai/kimi-k3.1-pro
Authorization: Bearer $NVIDIA_API_KEY
```

API availability, entitlement, quota, and capacity are account-dependent. An Oracle free VM does not make NVIDIA, Google, Telegram, or other API usage free. Check your account before relying on uninterrupted operation.

## Quick start on your computer

```bash
cp .env.example .env
cp profile.example.txt profile.txt
# Edit .env and profile.txt with your real values. Do not paste secrets in chat.
python3 -m unittest discover -s tests -v
python3 -m research_agent doctor
```

`doctor` does not print API keys or tokens. You can run `scan` without an NVIDIA key, but preparing drafts requires the key and a real `profile.txt`.

```bash
# Discover public listings and save leads; this never sends email.
python3 -m research_agent scan

# Start Telegram long polling and the optional discovery scheduler.
python3 -m research_agent bot
```

For Gmail authorization, follow [the deployment guide](docs/ORACLE_DEPLOY.md#4-gmail-oauth) or run:

```bash
python3 -m research_agent gmail-auth
# On a headless VM, use:
python3 -m research_agent gmail-auth --manual
```

## Telegram commands

| Command | Purpose |
| --- | --- |
| `/start`, `/help` | Show commands and the approval rule. |
| `/status` | Show non-secret configuration and pipeline counts. |
| `/scan` | Fetch public feeds and save new leads. |
| `/leads` | List recent leads and IDs. |
| `/prepare LEAD_ID` | Generate an email, sample, and terms for review. |
| `/draft LEAD_ID` | Review the generated email and included sample. |
| `/sample LEAD_ID` | Review the sample separately. |
| `/terms LEAD_ID` | Show or generate optional negotiation options. |
| `/approve LEAD_ID` | Approve the reviewed draft; this does **not** send it. |
| `/send LEAD_ID` | Send an approved draft through Gmail. |
| `/reject LEAD_ID` | Reject a lead. |
| `/setemail LEAD_ID EMAIL` | Save an email you verified yourself when the feed has none. |
| `/schedule on\|off\|status` | Control automatic discovery only. |

A typical manual flow is:

```text
/scan
/leads
/prepare LEAD_ID
/draft LEAD_ID
/sample LEAD_ID
/setemail LEAD_ID verified-person@example.com   # only if needed
/approve LEAD_ID
/send LEAD_ID
```

The inline buttons on a prepared draft provide the same approval/sample/send actions. Changing a recipient after approval is blocked; prepare a new draft instead.

## Configuration

Copy `.env.example` to `.env`. Important values:

| Variable | Meaning |
| --- | --- |
| `NVIDIA_API_KEY` | NVIDIA NIM bearer key; never commit it. |
| `NVIDIA_API_BASE_URL` | Defaults to `https://integrate.api.nvidia.com/v1`. |
| `NVIDIA_MODEL` | Defaults to the requested `moonshotai/kimi-k3.1-pro`. |
| `TELEGRAM_BOT_TOKEN` | Bot token from BotFather. |
| `TELEGRAM_ALLOWED_CHAT_IDS` | Comma-separated numeric owner chat IDs. |
| `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET` | Google OAuth desktop-client credentials. |
| `GMAIL_REDIRECT_URI` | Defaults to `http://127.0.0.1:8765/callback`. |
| `PROFILE_FILE` | Real owner skills/experience/portfolio file. |
| `SEARCH_SOURCES` | JSON array of public feed definitions. |
| `SEARCH_KEYWORDS` | Comma-separated listing filters. |
| `AUTO_SCAN` | `false` by default; discovery only. |
| `SCAN_INTERVAL_MINUTES` | Default `60`; minimum `5`. |

Example custom feed configuration (put this on one line in `.env`):

```text
SEARCH_SOURCES=[{"name":"My public feed","url":"https://example.com/opportunities.json","format":"json"}]
```

`format` can be `auto`, `json`, or `rss`. JSON feeds can use a top-level array or a `data`, `jobs`, `results`, `items`, `job_listings`, or `listings` array. RSS and Atom `<item>`/`<entry>` feeds are supported.

Only email addresses explicitly present in public feed data or supplied by you are used. The agent does not infer personal email addresses or bypass a listing's application instructions. Source names and listing links are retained for attribution; follow each feed provider's terms (RemoteOK requests attribution).

## Safety and scope

- **Human approval is mandatory for every email.** There is no automatic-send setting.
- Use public sources and contact only where outreach is appropriate; honor opt-outs and application instructions.
- Do not use the agent for mass spam, deceptive claims, harassment, or unauthorized collection of personal data.
- Review every AI draft and sample. The model can make mistakes even when following the prompt.
- Negotiation options are discussion aids, not contracts or commitments. You remain responsible for the final terms.
- This MVP discovers configured public feeds; it does not perform unrestricted web scraping or private-data collection.

## Tests and diagnostics

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q research_agent tests
python3 -m research_agent doctor
# Optional live NVIDIA model-list check (requires your key):
python3 -m research_agent doctor --check-api
```

Runtime data is in `data/` and is ignored by Git. `.env`, `profile.txt`, SQLite databases, OAuth state, and Gmail tokens are also ignored. Protect the token file and VM with SSH keys and owner-only permissions.

## Oracle deployment

See [docs/ORACLE_DEPLOY.md](docs/ORACLE_DEPLOY.md) for the complete VM, systemd, Gmail, Telegram, and troubleshooting steps. The service uses Telegram long polling, so no inbound firewall rule or HTTPS webhook is needed.
