"""
core/kite_client.py

Manages the KiteConnect session.  All other modules call `get_kite()` to get
an authenticated KiteConnect instance — they never touch env vars directly.
"""
import os

from kiteconnect import KiteConnect

from utils.logger import get_logger

log = get_logger("kite_client")


def get_kite() -> KiteConnect:
    """
    Returns an authenticated KiteConnect instance using credentials from .env.

    Raises:
        EnvironmentError: if KITE_API_KEY or KITE_ACCESS_TOKEN are missing.
        kiteconnect.exceptions.TokenException: if the access token is expired.
    """
    api_key      = os.environ.get("KITE_API_KEY", "").strip()
    access_token = os.environ.get("KITE_ACCESS_TOKEN", "").strip()

    if not api_key:
        raise EnvironmentError("KITE_API_KEY is not set in .env")
    if not access_token:
        raise EnvironmentError("KITE_ACCESS_TOKEN is not set in .env")

    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)

    log.debug("KiteConnect session initialised (api_key=%s...)", api_key[:6])
    return kite


def verify_connection(kite: KiteConnect) -> dict:
    """
    Calls kite.profile() to confirm the token is valid and the session is live.
    Returns the profile dict on success.

    Raises on auth failure so the caller can handle it explicitly.
    """
    from kiteconnect.exceptions import TokenException

    log.info("Verifying Kite connection ...")
    try:
        profile = kite.profile()
    except TokenException as e:
        log.error("Authentication failed: %s", e)
        log.error("Your KITE_ACCESS_TOKEN is expired or wrong.")
        log.error("Run:  .venv\\Scripts\\python.exe generate_token.py   to get a fresh token.")
        raise

    log.info(
        "Connected  |  user: %s (%s)  |  broker: %s",
        profile.get("user_name"),
        profile.get("user_id"),
        profile.get("broker"),
    )
    log.debug("Full profile: %s", profile)
    return profile
