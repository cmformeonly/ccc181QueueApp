"""Small validation helpers shared by the web routes and the API."""
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(email):
    """Something@something.something, no spaces, up to 120 characters."""
    return len(email) <= 120 and EMAIL_RE.match(email) is not None
