# Deploy on Oracle Cloud Infrastructure Always Free

This guide deploys the agent as a persistent Python process on an OCI VM. It deliberately uses **Telegram long polling**, not a webhook. Therefore you do not need to open ports 80/443 inbound, configure a domain, or install a reverse proxy.

> Oracle Always Free resources have eligibility, capacity, home-region, and idle-reclamation conditions. NVIDIA model access and API quotas are separate from Oracle's free compute. Check current terms and your account limits before relying on the agent.

## 1. Create the VM

1. Sign in to [Oracle Cloud Console](https://cloud.oracle.com/) and select your **home region**.
2. Open **Compute → Instances → Create instance**.
3. Choose an Always Free-eligible shape, such as `VM.Standard.E2.1.Micro`, or an `VM.Standard.A1.Flex` configuration within your account's Always Free OCPU/memory quota.
4. Choose Ubuntu 24.04 (or another image supported by your tenancy), create the VM with outbound internet access (a public IP or NAT), and create it.
5. You do **not** need to add inbound TCP rules for this application. Outbound HTTPS to Telegram, NVIDIA, Google, and your public feeds is required.

If Oracle reports “out of host capacity,” try another availability domain in the home region or wait; this is a capacity issue, not an application error.

## 2. Copy the repository to the VM

SSH into the VM as `ubuntu` (or your chosen user). The examples use `/opt/research-agent`.

If the branch containing this code has been pushed, clone it:

```bash
sudo mkdir -p /opt
sudo git clone https://github.com/ayadava001/Research-collecting-source-.git /opt/research-agent
sudo chown -R "$USER:$USER" /opt/research-agent
cd /opt/research-agent
# Check out the branch containing this agent if your clone defaults to another branch.
git checkout arena/b2501e7e-research-collecting-source
```

If you are copying files from your computer instead, place the repository at `/opt/research-agent` and continue. Do not copy any real `.env`, token, database, or profile file into Git.

Install the small prerequisites:

```bash
sudo apt update
sudo apt install -y python3 git
cd /opt/research-agent
python3 --version
```

No `pip install` is needed for the runtime because it uses the standard library.

## 3. Create local configuration

```bash
cd /opt/research-agent
mkdir -p data
cp .env.example .env
cp profile.example.txt profile.txt
nano .env
nano profile.txt
```

Fill in:

- `NVIDIA_API_KEY` and leave `NVIDIA_MODEL=moonshotai/kimi-k3.1-pro` unless you intentionally choose another available model.
- `TELEGRAM_BOT_TOKEN` from BotFather.
- `TELEGRAM_ALLOWED_CHAT_IDS` with your numeric Telegram chat ID.
- Google OAuth values described below.
- Real, truthful skills, experience, portfolio links, availability, and rates in `profile.txt`.

Save `.env` and `profile.txt` locally; do not paste credentials into chat or commit them.

Run the offline checks:

```bash
python3 -m unittest discover -s tests -v
python3 -m research_agent doctor
```

## 4. Gmail OAuth

The app requests only `https://www.googleapis.com/auth/gmail.send`; it does not request inbox-reading access.

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Create or select a project.
3. Open **APIs & Services → Library**, find **Gmail API**, and enable it.
4. Open **APIs & Services → OAuth consent screen**. Choose the appropriate user type, complete the required information, and add your Gmail address as a test user when using an external/testing app.
5. Open **APIs & Services → Credentials → Create Credentials → OAuth client ID**.
6. Choose **Desktop app** (installed app), create it, and copy the client ID and secret into `.env` as `GMAIL_CLIENT_ID` and `GMAIL_CLIENT_SECRET`.
7. Keep `GMAIL_REDIRECT_URI=http://127.0.0.1:8765/callback` unless your Google client configuration requires a different loopback URI.

### Authorize from a headless VM

The simplest method is the manual flow:

```bash
cd /opt/research-agent
python3 -m research_agent gmail-auth --manual
```

1. Open the printed Google URL in a browser on your computer.
2. Sign in and approve **send email** permission.
3. If the loopback callback page cannot be reached, copy the **full URL from the browser address bar**—the authorization code is still in its query string.
4. Paste that full URL into the VM terminal when prompted. You can paste just the code instead; the locally saved OAuth state is used for that manual flow.
5. Confirm that `data/gmail_tokens.json` exists. It is written with owner-only permissions.

To check without displaying token values:

```bash
python3 -m research_agent gmail-status
```

If authorization expires or you change Google clients, run `gmail-auth --manual` again. Never commit or share the token file.

## 5. Find your Telegram chat ID and test

1. Create a bot with `@BotFather` and copy its token into `.env`.
2. Send a message to your bot in Telegram.
3. Obtain your numeric chat ID with a trusted Telegram ID tool such as `@userinfobot`, or another method you trust. Put that number in `TELEGRAM_ALLOWED_CHAT_IDS`.
4. Start the bot in the foreground for the first test:

```bash
cd /opt/research-agent
python3 -m research_agent bot
```

5. In Telegram, try `/start`, `/status`, and `/scan`.
6. Use `/leads` to get a lead ID. If a listing has no explicit email, use `/setemail LEAD_ID verified-address@example.com` only after you have verified the address yourself.
7. Test `/prepare LEAD_ID`, review `/draft LEAD_ID` and `/sample LEAD_ID`, then `/approve LEAD_ID`, and only then `/send LEAD_ID`.

Stop the foreground test with `Ctrl+C` before installing the service.

You can also test discovery without Telegram:

```bash
python3 -m research_agent scan
python3 -m research_agent leads
```

Feed warnings are normal if a third-party feed changes or blocks requests. Add another public JSON/RSS source through `SEARCH_SOURCES` rather than scraping private pages.

## 6. Install the persistent systemd service

The supplied unit assumes the repository is `/opt/research-agent` and the Linux user is `ubuntu`. Change `User=`/`Group=` if your VM user differs.

```bash
cd /opt/research-agent
sudo cp deploy/research-agent.service /etc/systemd/system/research-agent.service
sudo systemctl daemon-reload
sudo systemctl enable --now research-agent
sudo systemctl status research-agent --no-pager
```

Watch logs:

```bash
sudo journalctl -u research-agent -f
```

Restart after configuration or code changes:

```bash
sudo systemctl restart research-agent
sudo systemctl status research-agent --no-pager
```

The service restarts automatically after a failure or VM reboot. Enable automatic **discovery** from Telegram with `/schedule on`; use `/schedule off` to disable it. Email sending remains manual even when scheduling is on.

## 7. Routine operation and backups

- Check `sudo systemctl status research-agent` and `journalctl -u research-agent` if Telegram stops responding.
- Run `python3 -m research_agent doctor` after changing configuration.
- Back up `data/agent.db` and `data/gmail_tokens.json` securely and encrypt backups. The token file grants Gmail send access.
- Keep `.env`, `profile.txt`, `data/`, and credentials out of Git.
- Review leads and drafts regularly; do not let a feed or model output direct the agent to ignore these rules.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `NVIDIA_API_KEY is not configured` | Add the key to `/opt/research-agent/.env`, then restart the service. |
| NVIDIA 401/403/404 | Check key validity and whether your account is entitled to this exact model/endpoint. |
| NVIDIA 429/503 or pending response | Check quota/capacity and retry later; do not assume the endpoint is unlimited or free. |
| Telegram `chat not found` or ignored commands | Verify the numeric chat ID and that the message came from an allowed chat. |
| Telegram polling errors | Check outbound HTTPS, bot token, and service logs. Long polling needs no inbound port. |
| Gmail token expired | Run `python3 -m research_agent gmail-auth --manual` again. |
| Gmail send fails | Verify Gmail API is enabled, OAuth consent/test user is correct, and the lead is approved with a valid explicit email. |
| No leads found | Check `SEARCH_SOURCES`, keyword filters, feed warnings, and whether listings match your keywords. |
| Oracle VM unavailable | Check Always Free capacity, home-region rules, and Oracle's idle-reclamation policy. |

## Security checklist

- Use SSH keys and keep the VM user unprivileged where possible.
- Do not open unnecessary inbound ports; polling only needs outbound HTTPS.
- Keep `.env`, `profile.txt`, `data/gmail_tokens.json`, and `data/agent.db` out of Git.
- Do not paste API keys, OAuth tokens, or bot tokens into chat.
- Treat feed text and model output as untrusted data. Review before approval or sending.
- Do not use this system for mass spam, deception, harassment, or unauthorized personal-data collection.
