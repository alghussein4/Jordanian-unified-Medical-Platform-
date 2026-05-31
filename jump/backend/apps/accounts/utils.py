import re


def generate_username(full_name: str) -> str:
    """Build a base username of the form ``FirstnameLastinitial``.

    Examples:
        "Ahmad Nabulsi"      -> "AhmadN"
        "nour saleh"         -> "NourS"
        "Madonna"            -> "Madonna"
        ""                   -> "User"

    Non-ASCII letters (e.g. Arabic) are stripped; if nothing usable remains
    the base falls back to "User".
    """
    parts = [p for p in re.split(r"\s+", (full_name or "").strip()) if p]
    if not parts:
        return "User"

    first = re.sub(r"[^A-Za-z]", "", parts[0])
    last_initial = ""
    if len(parts) > 1:
        last = re.sub(r"[^A-Za-z]", "", parts[-1])
        last_initial = last[:1]

    base = first + last_initial
    if not base:
        return "User"
    return base[:1].upper() + base[1:]


def generate_unique_username(full_name: str) -> str:
    """Return a username unique across the User table.

    Collisions are resolved by appending an incrementing numeric suffix:
    ``AhmadN``, ``AhmadN2``, ``AhmadN3`` ...
    """
    from .models import User

    base = generate_username(full_name)
    candidate = base
    n = 2
    while User.objects.filter(username=candidate).exists():
        candidate = f"{base}{n}"
        n += 1
    return candidate
