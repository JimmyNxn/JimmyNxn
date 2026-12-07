"""One-off interactive login that creates the Garmin token store.

Run this on your own machine, never on the server. Your password and MFA code
are used once and are not saved; only the resulting OAuth tokens are written,
with owner-only permissions.

    garmin-mcp-login                    # writes to ~/.garminconnect (or $GARMINTOKENS)
    garmin-mcp-login --print            # also prints a base64 blob for a secret store
"""

from __future__ import annotations

import argparse
import base64
import getpass
import os
from pathlib import Path

from garminconnect import Garmin


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--tokenstore", default=os.getenv("GARMINTOKENS", "~/.garminconnect"))
    parser.add_argument("--print", action="store_true", help="print tokens as base64 for upload")
    args = parser.parse_args()

    path = Path(args.tokenstore).expanduser()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)

    email = input("Garmin email: ").strip()
    password = getpass.getpass("Garmin password: ")

    client = Garmin(email, password, prompt_mfa=lambda: input("MFA code: ").strip())
    client.login(tokenstore=str(path))
    del password

    for f in path.iterdir():
        f.chmod(0o600)

    print(f"Logged in as {client.get_full_name()}. Tokens saved to {path}")
    if args.print:
        blob = base64.b64encode(client.client.dumps().encode()).decode()
        print("\nGARMIN_TOKENS_B64 (treat like a password):\n" + blob)


if __name__ == "__main__":
    main()
