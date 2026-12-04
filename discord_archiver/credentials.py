from dataclasses import dataclass

BOT_TOKEN_NAMES = ("DISCORD_TOKEN", "DISCORD_BOT_TOKEN", "BOT_TOKEN", "TOKEN")
USER_TOKEN_NAME = "TOS_BREAKING_USER_TOKEN"
MISSING_TOKEN = (f"no token: put a bot token in {', '.join(BOT_TOKEN_NAMES)} "
                 f"(or a user token in {USER_TOKEN_NAME}), in the environment or ./.env")


@dataclass(frozen=True, slots=True)
class Authorization:
    header: str
    is_user_token: bool


def unquoted(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value.split(" #")[0].strip()


def parse_dotenv(text):
    pairs = (line.strip().removeprefix("export ").partition("=") for line in text.splitlines()
             if line.strip() and not line.lstrip().startswith("#"))
    return {key.strip(): unquoted(value) for key, separator, value in pairs if separator}


def first_set(names, sources):
    return next((source[name] for source in sources for name in names if source.get(name)), None)


def find_authorization(environ, dotenv):
    sources = (environ, dotenv)
    bot_token = first_set(BOT_TOKEN_NAMES, sources)
    if bot_token:
        return Authorization(f"Bot {bot_token}", False)
    user_token = first_set((USER_TOKEN_NAME,), sources)
    return Authorization(user_token, True) if user_token else None
