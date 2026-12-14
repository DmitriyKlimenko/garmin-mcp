"""One-time Garmin Connect login with MFA.

Run it from the project folder:

    uv run garmin-auth            # log in (skips if saved tokens still work)
    uv run garmin-auth --force    # log in again even if tokens exist

It asks for email, password and the MFA code, then saves tokens to
~/.garminconnect. The password is never stored: after this, server.py
logs in with the tokens only.
"""

import argparse
import getpass
import sys
from pathlib import Path

from garminconnect import Garmin, GarminConnectAuthenticationError

TOKENSTORE = Path("~/.garminconnect").expanduser()


def tokens_work() -> str | None:
    """Return the account name if the saved tokens still log in, else None."""
    if not TOKENSTORE.exists():
        return None
    try:
        garmin = Garmin()
        garmin.login(str(TOKENSTORE))
        return garmin.get_full_name() or "unknown"
    except Exception:
        return None


def ask_mfa_code() -> str:
    # Garmin calls this function only if the account has MFA turned on.
    return input("MFA code (from email or authenticator app): ").strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Log in to Garmin Connect once and save tokens.")
    parser.add_argument("--force", action="store_true", help="log in again even if saved tokens work")
    args = parser.parse_args()

    if not args.force:
        name = tokens_work()
        if name:
            print(f"Saved tokens in {TOKENSTORE} still work (account: {name}). Nothing to do.")
            print("Use --force to log in again.")
            return

    email = input("Garmin email: ").strip()
    password = getpass.getpass("Garmin password (hidden): ")

    garmin = Garmin(email, password, prompt_mfa=ask_mfa_code)
    try:
        # No tokenstore here: we want a fresh login with the credentials.
        garmin.login()
    except GarminConnectAuthenticationError as e:
        sys.exit(f"Login failed: {e}")

    # Save the tokens. dump() creates the folder with access for you only (0700).
    garmin.client.dump(str(TOKENSTORE))
    print(f"Logged in as {garmin.get_full_name()}. Tokens saved to {TOKENSTORE}.")


if __name__ == "__main__":
    main()
