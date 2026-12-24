# Setup Guide

Practical setup for running the project on your computer, and hosting it (section 9). This is a personal decision-aid app; it never places trades and is not financial advice.

## Prerequisites

- Python 3.11+ (repo currently runs with uv-managed env)
- [uv](https://docs.astral.sh/uv/)
- Internet access for price fetching (yfinance/Stooq) and Telegram
- A Telegram account (only if you want alerts)

## 1) Install dependencies

From the repo root:

```bash
cd /path/to/vigilant-octo
uv sync
```

## 2) Configure watchlist and thresholds

- `config/watchlist.yaml` — ETFs to track (default: `IVV.AX`, `VAS.AX`, `VGS.AX`, `VOO`, `VTI`).
- `config/thresholds.yaml` — all scoring/decision thresholds (do not hard-code thresholds in code).

## 3) Initialize the database

```bash
uv run python -m src.db
```

Creates `data/vigilant_octo.db` and seeds the `etf` table from `config/watchlist.yaml`. Safe to run multiple times.

## 4) Fetch prices and compute verdicts

```bash
uv run python -m src.fetch_prices    # 10y daily prices (yfinance, Stooq fallback)
uv run python -m src.indicators      # SMA200, 12m high/low, drawdown, RSI
uv run python -m src.verdict         # score/verdict/confidence/target/reason
```

Optional market filter for fetch/indicators/verdict: `--market ASX` or `--market US`.

Or run the full daily pipeline (recommended):

```bash
uv run python -m src.scheduler --market ASX
uv run python -m src.scheduler --market US
# or both markets: uv run python -m src.scheduler
```

The scheduler is idempotent and logs each step to `job_run`.

## 5) Run the dashboard

```bash
uv run streamlit run src/dashboard.py
```

Open the local URL shown by Streamlit and press **Update data**. The **Learn** screen explains how to use each screen.

## 6) Tests / smoke checks

```bash
uv run python main.py     # Phase 0 smoke check (loads config files)
uv run pytest -q          # full test suite
```

## 7) Telegram notifications (optional, Phase 8)

### Create bot and get credentials

1. In Telegram, open **@BotFather**.
2. Send `/newbot` and follow the prompts.
3. Copy the bot token BotFather gives you (keep it secret; rotate with BotFather if leaked).
4. Open your new bot chat and send it any message (e.g. `hi`).
5. Get your chat ID:

```bash
curl -s "https://api.telegram.org/bot<YOUR_BOT_TOKEN>/getUpdates"
```

Find `"chat":{"id": ...}` in the response.

### Save the credentials (never commit secrets)

```bash
cp -n .env.example .env
```

Put the values in `.env` as `TELEGRAM_BOT_TOKEN=...` and `TELEGRAM_CHAT_ID=...`. The app loads this file itself. It is gitignored; do not put secrets in code, YAML config, logs or the database.

### Send a test message

```bash
uv run python -m src.notify --test
```

Expected: `Test message sent.` and a Telegram message arrives.

### Check verdict-change notifications

```bash
uv run python -m src.notify --check-verdicts
```

This sends only when a verdict changed for an ETF (and dedupes repeated state). Quiet hours (Sydney, default 22:00–07:00) hold messages as `held_for_quiet_hours`.

### Flush held quiet-hours messages

```bash
uv run python -m src.notify --flush-held
```

## 8) Scheduler (daily runs)

See section 10 for your own computer, or section 9, step 7, for a server. Use one or the other, never both.

## Troubleshooting

- **`No active ETFs found` / empty dashboard:** run `uv run python -m src.db` then fetch/compute pipeline.
- **Price fetch fails:** rerun; yfinance is primary and Stooq is fallback. Check network access.
- **`Not enough data` verdict:** ETF needs at least 250 trading days of history.
- **Telegram test fails:** confirm both values are in `.env`, bot token is valid, and you sent the bot a first message.
- **No verdict-change notification:** notifier only sends on verdict changes; first run may have no previous verdict to compare.

## Safety / rules

- Decision aid only, not financial advice.
- The app never places trades or connects to a brokerage.
- Free data sources only.
- Secrets stay in environment variables.

## 9) Hosting on Oracle Cloud (free)

Goal: the daily update and phone alerts keep working while your laptop is off, and only you can open the dashboard.

You end up with a small Linux computer in Oracle's data centre (a "virtual machine", or server) that you control by typing commands from your laptop. Tailscale is a private network joining the server, your laptop and your phone.

Oracle's screens and terms change. Check the [Always Free page](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) before you start. These steps have not yet been run end to end for this app.

**Know before you start**

- Oracle may take back a free server that sits idle for 7 days, and this app is mostly idle. Keep copies of the database at home (step 10).
- You may see "out of host capacity". Try another availability domain, or try again later.
- Sign-up normally asks for a payment card. Only create items marked **Always Free-eligible**.
- The dashboard has **no login**. Never open port 8501 to the internet, and do not use `tailscale funnel` (it makes the page public).

Commands marked **laptop** are typed on your own computer, **server** on the Oracle machine. Replace words in `<angle brackets>`.

### Step 1: create the account

Sign up at https://www.oracle.com/cloud/free/. Pick Sydney or Melbourne as the home region if offered. It cannot be changed later for free resources.

### Step 2: make an SSH key (laptop)

An SSH key is a pair of files that lets your laptop sign in to the server without a password.

```bash
ssh-keygen -t ed25519 -f ~/.ssh/oracle_etf
cat ~/.ssh/oracle_etf.pub
```

Copy the line printed by the second command. Never share the file without `.pub`.

### Step 3: create the server (Oracle website)

Create a compute instance with:

- **Image:** Ubuntu (a current LTS version)
- **Shape:** `VM.Standard.A1.Flex` (Ampere), 1 OCPU and 6 GB memory
- **Networking:** a public subnet with a public IPv4 address
- **SSH keys:** paste the line from step 2

Note the public IP address, then connect from your **laptop**:

```bash
ssh -i ~/.ssh/oracle_etf ubuntu@<public-ip>
```

### Step 4: prepare the server (server)

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl cron
sudo timedatectl set-timezone Australia/Sydney
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
```

### Step 5: download the app (server)

Keep the GitHub repository private. Give the server read-only access with its own key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub
```

On GitHub open the repository, then **Settings, Deploy keys, Add deploy key**. Paste the line and leave write access off. Then:

```bash
git clone git@github.com:beautifularchitecture/vigilant-octo.git
cd vigilant-octo
uv sync
```

Only code that has been committed and pushed from your laptop arrives here.

### Step 6: move your data and keys (laptop, in the project folder)

Stop the dashboard and any scheduled job on the laptop first. From now on the server holds the only live database.

```bash
uv run python -m src.backup
scp -i ~/.ssh/oracle_etf "$(ls -t data/backups/*.db | head -1)" ubuntu@<public-ip>:vigilant-octo/data/vigilant_octo.db
scp -i ~/.ssh/oracle_etf .env ubuntu@<public-ip>:vigilant-octo/.env
```

Then on the **server**:

```bash
cd ~/vigilant-octo
chmod 600 .env
uv run python -m src.scheduler
uv run python -m src.notify --test
```

Check that prices downloaded and the test message reached your phone. Free price services sometimes refuse cloud servers, so read the output for errors.

### Step 7: run the daily update and weekly backup (server)

Run `crontab -e` and add:

```cron
0 8,18 * * * /home/ubuntu/vigilant-octo/scripts/run_daily.sh
0 9 * * 0 cd /home/ubuntu/vigilant-octo && /home/ubuntu/.local/bin/uv run python -m src.backup >> data/cron.log 2>&1
```

### Step 8: keep the dashboard running (server)

Paste the whole block. It creates a service that starts the dashboard at boot and restarts it if it stops.

```bash
sudo tee /etc/systemd/system/etf-dashboard.service > /dev/null <<EOF
[Unit]
Description=ETF decision aid dashboard
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$HOME/vigilant-octo
ExecStart=$HOME/.local/bin/uv run streamlit run src/dashboard.py --server.headless true
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now etf-dashboard
systemctl status etf-dashboard --no-pager
```

It should say `active (running)`. It listens only on the server itself, as set in `.streamlit/config.toml`.

### Step 9: open it privately with Tailscale

On the **server**:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
sudo tailscale serve --bg 8501
tailscale serve status
```

`tailscale up` prints a link: open it and sign in. If `serve` asks you to enable HTTPS, follow its link and run it again.

Install the Tailscale app on your phone and laptop and sign in to the same account. Open the `https://...ts.net` address shown by `tailscale serve status`.

In the Tailscale admin page, you can disable key expiry for the server so it does not drop off after some months. Protect that account with two-step sign-in.

### Step 10: looking after it

**Copy a backup home** about once a month (**laptop**, with Tailscale on):

```bash
mkdir -p ~/etf-backups
scp -i ~/.ssh/oracle_etf "ubuntu@<server-tailscale-name>:vigilant-octo/data/backups/*.db" ~/etf-backups/
```

These contain your purchase records. If Oracle removes the server, repeat this guide and copy the newest backup back in step 6.

**Update the app** after you push changes (**server**):

```bash
cd ~/vigilant-octo
git pull
uv sync
sudo systemctl restart etf-dashboard
```

### If something goes wrong (server)

| Problem | Check |
|---|---|
| Dashboard does not open | `systemctl status etf-dashboard` and `journalctl -u etf-dashboard -n 50` |
| Private address does not work | `tailscale status` and `tailscale serve status`; is Tailscale on for your phone? |
| No alerts or old prices | `tail -50 ~/vigilant-octo/data/cron.log`; is the line still in `crontab -l`? |
| Duplicate alerts | The laptop schedule is still installed. Remove it with `crontab -e` on the laptop. |

**Other choices:** any always-on Linux computer (such as a Raspberry Pi) works with steps 4 to 10. Streamlit Community Cloud is not suitable: it sleeps when unused and cannot run the daily job.

## 10) Keys and daily schedule

Copy `.env.example` to `.env` and fill in what you want: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `OPENROUTER_API_KEY` (from https://openrouter.ai/keys). The app loads `.env` itself. Restart the dashboard after editing it.

Run once a day (and once more in the evening) with `crontab -e`:

```cron
0 8,18 * * * /path/to/repo/scripts/run_daily.sh
```

Any time of day is safe: an unfinished trading day is never stored. The computer must be on at those times.
