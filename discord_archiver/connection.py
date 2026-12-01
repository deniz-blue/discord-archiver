import os
import sys
from pathlib import Path

from .credentials import MISSING_TOKEN, find_authorization, parse_dotenv
from .discord import Discord


def connect(directory=Path(".")):
    dotenv_path = directory / ".env"
    dotenv = parse_dotenv(dotenv_path.read_text()) if dotenv_path.is_file() else {}
    authorization = find_authorization(os.environ, dotenv)
    if authorization is None:
        sys.exit(f"discord-archiver: {MISSING_TOKEN}")
    if authorization.is_user_token:
        print("discord-archiver: using a user token (TOS_BREAKING_USER_TOKEN)", file=sys.stderr)
    return Discord(authorization.header)
