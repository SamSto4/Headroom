"""Headroom's makers, shown side by side in every page's footer.

The makers are Sam (GitHub SamSto4) and Yoshi (GitHub YoshiBrownies). Each gets a name, a link to
their GitHub profile and a link to their LinkedIn. Both LinkedIn links are in. The
footer shows no LinkedIn link for a maker without one. To add one, put its full https URL in
`MAKERS`. No avatars: nothing loads from the internet.

A link only opens when clicked, in a new tab, and sends no referrer: nothing leaves the
computer on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Maker:
    name: str
    github: str  # username, e.g. "SamSto4"
    linkedin: str = ""  # full https URL, or "" while not known


# The makers' own profiles.
MAKERS: tuple[Maker, ...] = (
    Maker("Sam", "SamSto4", "https://www.linkedin.com/in/sam-stokar-598428406/"),
    Maker("Yoshi", "YoshiBrownies", "https://www.linkedin.com/in/yehoshua-briones-97052a348/"),
)


LINKEDIN_HOSTS = ("linkedin.com", "www.linkedin.com")


def linkedin_url(url: str) -> str | None:
    """`url` when it is an https link on LinkedIn itself (linkedin.com or www.linkedin.com), else None."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme != "https" or host not in LINKEDIN_HOSTS or parts.username or parts.password:
        return None
    return url


def makers() -> list[dict]:
    """Each maker for the footer: name, github (username), github_url, linkedin_url (None unless an https LinkedIn link)."""
    return [
        {
            "name": m.name,
            "github": m.github,
            "github_url": f"https://github.com/{m.github}",
            "linkedin_url": linkedin_url(m.linkedin),
        }
        for m in MAKERS
    ]
