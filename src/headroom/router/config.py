"""Which model, effort and agent file each tier uses.

The packaged `router.example.json` is the default. `<data folder>/router.json` overrides it
tier by tier (data folder: `HEADROOM_DATA`, else the platform's, the same rule as
`headroom.ingest.reader.data_dir`; not imported from there because that pulls in the whole
store and the hook has to stay fast). Models are aliases (haiku, sonnet, opus), never IDs.
A name the router does not know is not guessed at: that tier stays silent and the problem is
kept in `Config.problems` for `headroom doctor` (which does not exist yet).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

MODELS = ("haiku", "sonnet", "opus")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
TIERS = ("small", "medium", "large")
_AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def valid_agent_name(name: object) -> bool:
    """A plain file name stem: lower-case letters, digits and hyphens (fullmatch: no trailing newline)."""
    return isinstance(name, str) and _AGENT_NAME.fullmatch(name) is not None


def default_agent(tier: str) -> str:
    """The packaged default agent name for a tier."""
    return _packaged()["tiers"][tier]["agent"]


def _packaged() -> dict:
    # read beside this file: importlib.resources costs ~16 ms to import and the hook runs on every prompt
    return json.loads(Path(__file__).with_name("router.example.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Tier:
    model: str
    effort: str
    agent: str
    valid: bool = True


@dataclass(frozen=True)
class Config:
    tiers: dict[str, Tier]
    enabled: bool = True
    problems: list[str] = field(default_factory=list)


def data_dir() -> Path:
    if os.environ.get("HEADROOM_DATA"):
        return Path(os.environ["HEADROOM_DATA"]).expanduser()
    from headroom import platform  # lazy: the hook should not import it when HEADROOM_DATA is set

    return platform.data_dir()


def claude_dir() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    if base:
        return Path(base).expanduser()
    from headroom import platform

    return platform.claude_dir()


def user_config_path() -> Path:
    return data_dir() / "router.json"


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load(path: Path | None = None) -> Config:
    """The default config with the user's overrides; a broken user file is ignored."""
    base = _packaged()
    user = _read(path or user_config_path()) or {}
    enabled = user.get("enabled", base.get("enabled", True)) is not False
    problems: list[str] = []
    tiers: dict[str, Tier] = {}
    user_tiers = user.get("tiers") if isinstance(user.get("tiers"), dict) else {}
    for name in TIERS:
        merged = dict(base["tiers"][name])
        override = user_tiers.get(name)
        if isinstance(override, dict):
            merged.update({k: v for k, v in override.items() if k in ("model", "effort", "agent")})
        model, effort, agent = merged.get("model"), merged.get("effort"), merged.get("agent")
        valid = True
        if model not in MODELS:
            problems.append(f"tier {name}: unknown model {model!r} (use haiku, sonnet or opus); this tier stays silent")
            valid = False
        if effort not in EFFORTS:
            problems.append(f"tier {name}: unknown effort {effort!r}; this tier stays silent")
            valid = False
        if not valid_agent_name(agent):
            problems.append(f"tier {name}: agent name {agent!r} is not a plain file name; this tier stays silent")
            valid = False
        tiers[name] = Tier(str(model), str(effort), str(agent), valid)
    return Config(tiers, enabled, problems)


def model_alias(model_id: str | None) -> str | None:
    """haiku, sonnet or opus from a model ID found in a transcript, else None."""
    low = (model_id or "").lower()
    for alias in MODELS:
        if alias in low:
            return alias
    return None
