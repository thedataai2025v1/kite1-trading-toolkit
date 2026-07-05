"""
generate_token.py

Run this script each morning (or whenever your access token expires) to
generate a fresh KITE_ACCESS_TOKEN and automatically update your .env file.

Usage:
    .venv\Scripts\python.exe generate_token.py
"""
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from kiteconnect import KiteConnect

load_dotenv()

ENV_FILE = Path(__file__).parent / ".env"


def update_env_token(new_token: str) -> None:
    """Replace KITE_ACCESS_TOKEN value in .env file."""
    content = ENV_FILE.read_text(encoding="utf-8")
    # Replace existing token line if present
    if re.search(r"^KITE_ACCESS_TOKEN\s*=", content, re.MULTILINE):
        content = re.sub(
            r"^(KITE_ACCESS_TOKEN\s*=).*$",
            f"KITE_ACCESS_TOKEN={new_token}",
            content,
            flags=re.MULTILINE,
        )
    else:
        content += f"\nKITE_ACCESS_TOKEN={new_token}\n"
    ENV_FILE.write_text(content, encoding="utf-8")
    print(f"\n  .env updated successfully.")


def main() -> None:
    api_key    = os.environ.get("KITE_API_KEY", "").strip()
    api_secret = os.environ.get("KITE_API_SECRET", "").strip()

    if not api_key or not api_secret:
        print("ERROR: KITE_API_KEY or KITE_API_SECRET missing in .env")
        sys.exit(1)

    kite      = KiteConnect(api_key=api_key)
    login_url = kite.login_url()

    print("=" * 65)
    print("  KITE ACCESS TOKEN GENERATOR")
    print("=" * 65)
    print()
    print("STEP 1 — Open this URL in your browser and log in:")
    print()
    print(f"  {login_url}")
    print()
    print("STEP 2 — After login, the browser will redirect to 127.0.0.1")
    print("         (page will show an error — that is expected).")
    print("         Copy the FULL URL from the browser address bar.")
    print()
    print("         It looks like:")
    print("         https://127.0.0.1/?request_token=XXXXXXXXXX&action=login&status=success")
    print()

    raw = input("STEP 3 — Paste the full redirect URL (or just the request_token): ").strip()

    # Accept either a full URL or just the token
    match = re.search(r"request_token=([A-Za-z0-9]+)", raw)
    if match:
        request_token = match.group(1)
    elif re.match(r"^[A-Za-z0-9]{20,}$", raw):
        request_token = raw
    else:
        print("\nERROR: Could not find a request_token in what you pasted.")
        sys.exit(1)

    print(f"\n  request_token: {request_token[:8]}... (found)")
    print("  Exchanging for access token ...")

    try:
        data         = kite.generate_session(request_token, api_secret=api_secret)
        access_token = data["access_token"]
    except Exception as e:
        print(f"\nERROR generating session: {e}")
        print("  — Make sure you pasted the correct request_token (it expires in ~2 min).")
        sys.exit(1)

    print(f"\n  ACCESS TOKEN: {access_token}")
    print()

    choice = input("Update KITE_ACCESS_TOKEN in .env automatically? (y/n): ").strip().lower()
    if choice == "y":
        update_env_token(access_token)
        print("  Done! Run main.py now.")
    else:
        print("  Paste the token into .env manually as:")
        print(f"  KITE_ACCESS_TOKEN={access_token}")


if __name__ == "__main__":
    main()
