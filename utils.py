import re
from urllib.parse import urlsplit

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
ID_OFFSET = 100_000_000
RESERVED = {"api", "static", "health", "stats", "admin", "favicon.ico", "robots.txt"}
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")
MAX_URL_LEN = 2048

def base62_encode(number: int) -> str:
    if number < 0:
        raise ValueError("base62 values must be non-negative")
    if number == 0:
        return ALPHABET[0]
    res = []
    while number:
        number, rem = divmod(number, 62)
        res.append(ALPHABET[rem])
    return "".join(reversed(res))

def base62_decode(value: str) -> int:
    if not value:
        raise ValueError("base62 value cannot be empty")
    number = 0
    for char in value:
        try:
            number = number * 62 + ALPHABET.index(char)
        except ValueError as exc:
            raise ValueError(f"invalid base62 character: {char!r}") from exc
    return number

def is_valid_url(url: str) -> bool:
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LEN:
        return False
    if any(char.isspace() or ord(char) < 32 for char in url):
        return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return False
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False
        return parsed.username is None and parsed.password is None
    except ValueError:
        return False

def is_valid_alias(alias: str) -> bool:
    return bool(ALIAS_RE.fullmatch(alias)) and alias.lower() not in RESERVED