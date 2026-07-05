# Kite API — How to Get Your 3 Credentials

You need three values for your `.env` file:
- `KITE_API_KEY`
- `KITE_API_SECRET`
- `KITE_ACCESS_TOKEN`

---

## Part 1 — Get API Key and API Secret (one-time setup)

### Step 1 — Go to the Kite Developer Portal
Open this URL in your browser:
```
https://developers.kite.trade
```
Click **Login** → sign in with your regular Zerodha / Kite trading account credentials.

---

### Step 2 — Create a New App
1. After login, click **"Create new app"**
2. Fill in the form:
   | Field | What to enter |
   |---|---|
   | App name | Any name, e.g. `Kite1Bot` |
   | App type | **Connect** |
   | Redirect URL | `https://127.0.0.1` (used locally — explained in Part 2) |
   | Description | Optional |
3. Click **Create**

---

### Step 3 — Copy API Key and API Secret
After the app is created, you will see a dashboard with:
- **API key** — copy this → paste as `KITE_API_KEY` in your `.env`
- **API secret** — click "Show secret" → copy → paste as `KITE_API_SECRET` in your `.env`

> Keep your API secret private. Never share or commit it to git.

---

## Part 2 — Get Access Token (required every trading day)

The access token **expires daily** — specifically at 6:30 AM IST the next day when Zerodha resets sessions.
You need to regenerate it each morning before running the bot.

> Once Step 2 (auth module) is built, `main.py` will automate this. For now, here is the manual process.

---

### Step 4 — Open the Kite Login URL
Replace `YOUR_API_KEY` with your actual key and open this URL in a browser:
```
https://kite.zerodha.com/connect/login?api_key=YOUR_API_KEY&v=3
```
Log in with your Zerodha trading credentials (user ID + password + 2FA PIN/TOTP).

---

### Step 5 — Grab the Request Token from the Redirect URL
After successful login, the browser will redirect to your redirect URL (`https://127.0.0.1`).
The page will show an error (that's OK — you only need the URL in the browser address bar):
```
https://127.0.0.1/?request_token=XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX&action=login&status=success
```
Copy the long string after `request_token=`. This is your **request token** (valid for a few minutes only).

---

### Step 6 — Exchange Request Token for Access Token
Once Step 2 of Kite1 is built, the app will do this automatically. Until then, you can run this one-liner in the project venv to generate your access token:

```python
# Run this in: Kite1/.venv/Scripts/python.exe
from kiteconnect import KiteConnect
import hashlib

api_key      = "YOUR_API_KEY"
api_secret   = "YOUR_API_SECRET"
request_token = "PASTE_REQUEST_TOKEN_HERE"

kite = KiteConnect(api_key=api_key)
data = kite.generate_session(request_token, api_secret=api_secret)
print("ACCESS TOKEN:", data["access_token"])
```

Copy the printed access token → paste as `KITE_ACCESS_TOKEN` in your `.env`.

---

## Your `.env` File (final result)

```env
KITE_API_KEY=abcd1234efgh5678
KITE_API_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
KITE_ACCESS_TOKEN=yyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyy
```

---

## Quick Reference — Expiry & Limits

| Credential | Expires | Notes |
|---|---|---|
| API Key | Never | Tied to your app; regenerate only if compromised |
| API Secret | Never | Same — keep it secret |
| Access Token | 6:30 AM IST next day | Must refresh every trading morning |

## Kite API Plan Limits (as of 2025)

| Plan | Price | API calls/sec | Historical data |
|---|---|---|---|
| Connect (free tier) | Free | 3 req/s | 60 days only |
| Connect (paid) | ₹2,000/month | 10 req/s | Full history (2010+) |

> For EMA-200 you need at least ~300 calendar days of history.
> The free tier only gives 60 days, which is enough for EMA-9/21/50 but **not** EMA-200.
> Either subscribe to the paid plan or we can work around it using a fallback calculation.

---

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `Invalid api_key` | Wrong or missing key | Double-check `.env` — no extra spaces |
| `Invalid checksum` | Wrong API secret | Re-copy the secret from the portal |
| `Token expired` | Access token is stale | Repeat Steps 4–6 to get a fresh token |
| Redirect shows error page | Normal for `127.0.0.1` | Just copy the URL — the token is in it |
| `Forbidden` on redirect | 2FA not completed | Complete TOTP/PIN step on the login page |
