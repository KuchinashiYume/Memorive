"""The leaderboard preferences, and the exchange rates the usage panel converts costs with. The leaderboard
itself was taken out in 3.00; its preferences file stays for the display currency and so that a settings
bundle (export_bundle.py) can still be exported and imported, an earlier version's included.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from threading import RLock

from memorive.platform.json_files import canonical_sha256
from memorive.models.identity import number

PREF_SCHEMA = "ModelLeaderboardPreferences-v2"
# Files written while LiveBench held the first slot (before 2026-11-22). Their weights {artificial-analysis: 100,
# epoch-ai: 0} are the former default and follow the current one; in a v2 file the same weights mean LMArena only.
FORMER_PREF_SCHEMA = "ModelLeaderboardPreferences-v1"
# Ability by default: Epoch AI's capability index and LMArena's text board (slot "artificial-analysis")
# in equal parts.
DEFAULTS = {"currency": "USD", "weights": {"artificial-analysis": 50, "epoch-ai": 50},
            "preset": "general", "ability_weight": 70, "cost_weight": 30,
            "input_ratio": 0.8, "stars": []}
FORMER_DEFAULT_WEIGHTS = {"artificial-analysis": 100, "epoch-ai": 0}
PRESETS = {"general": (1, 1, 1, 1, 1, 1, 1),
           "research": (20, 5, 5, 10, 20, 20, 20),
           "coding": (15, 30, 30, 10, 5, 5, 5)}


def validate_preferences(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULTS):
        raise ValueError("LEADERBOARD_PREFERENCES_INVALID")
    result = deepcopy(value)
    if result["currency"] == "RMB":
        result["currency"] = "CNY"
    if result["currency"] not in {"USD", "CNY", "JPY"} or result["preset"] not in PRESETS:
        raise ValueError("LEADERBOARD_PREFERENCES_INVALID")
    weights = result["weights"]
    if not isinstance(weights, dict) or not 1 <= len(weights) <= 16 or any(
        not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", k) or number(v) is None or not 0 <= v <= 1000
        for k, v in weights.items()
    ) or sum(weights.values()) <= 0:
        raise ValueError("LEADERBOARD_WEIGHTS_INVALID")
    a, c = result["ability_weight"], result["cost_weight"]
    if any(number(v) is None or not 0 <= v <= 1000 for v in (a, c)) or a + c == 0:
        raise ValueError("LEADERBOARD_WEIGHTS_INVALID")
    if number(result["input_ratio"]) is None or not 0 <= result["input_ratio"] <= 1:
        raise ValueError("LEADERBOARD_RATIO_INVALID")
    stars = result["stars"]
    if not isinstance(stars, list) or len(stars) > 20000 or any(
        not isinstance(v, str) or not re.fullmatch(r"[a-f0-9]{64}", v) for v in stars
    ) or len(stars) != len(set(stars)):
        raise ValueError("LEADERBOARD_STARS_INVALID")
    result["stars"] = sorted(stars)
    return result


class LeaderboardService:
    def __init__(self, profile_root):
        self.path = Path(profile_root) / "leaderboard_preferences.json"
        self.lock = RLock()

    def _load(self):
        if not self.path.exists():
            return {"schema_version": PREF_SCHEMA, "revision": 0, "preferences": deepcopy(DEFAULTS)}
        value = json.loads(self.path.read_text(encoding="utf-8"))
        digest = value.pop("sha256", None)
        if (digest != canonical_sha256(value) or value.get("schema_version") not in {PREF_SCHEMA, FORMER_PREF_SCHEMA}
                or type(value.get("revision")) is not int):
            raise ValueError("LEADERBOARD_PREFERENCES_CORRUPT")
        preferences = value["preferences"]
        if not isinstance(preferences, dict):
            raise ValueError("LEADERBOARD_PREFERENCES_INVALID")
        if value["schema_version"] == FORMER_PREF_SCHEMA and preferences.get("weights") == FORMER_DEFAULT_WEIGHTS:
            # Never changed by the person: follow the default (Epoch AI and LMArena), not the stalled LiveBench.
            preferences = {**preferences, "weights": deepcopy(DEFAULTS["weights"])}
        value["schema_version"] = PREF_SCHEMA  # the next save writes v2, where 100 / 0 means LMArena only
        value["preferences"] = validate_preferences({**deepcopy(DEFAULTS), **preferences})
        return value


def exchange_rates(preferences, sources, *, clock=None):
    """The display currency and the latest saved ECB reference rates (units per US dollar) for the usage panel
    (desktop/accounting). Reads saved files only."""
    now = (clock or (lambda: datetime.now(timezone.utc)))()
    user = preferences._load()
    config = next((s for s in sources._load()["sources"] if s["format"] == "ECB_FX_XML"), None)
    fx = None
    try:
        snapshot = sources._latest(config) if config else None
    except (OSError, ValueError, TypeError, KeyError):
        snapshot = None
    rate = snapshot["records"][0].get("fx") if snapshot and snapshot["records"] else None
    if rate:
        age = (now - datetime.fromisoformat(snapshot["retrieved_at"].replace("Z", "+00:00"))).total_seconds()
        last = (sources._last_refresh(config) or {}).get("status")
        fx = {**deepcopy(rate), "id": snapshot["sha256"], "source": config["display_name"],
              "fetchedAt": snapshot["retrieved_at"],
              "refreshFailed": not 0 <= age <= config["ttl_days"] * 86400 or last not in {None, "PASS"}}
    return {"schema_version": "DisplayExchangeRates-v1", "currency": user["preferences"]["currency"], "fx": fx,
            "revision": canonical_sha256({"preferences": user["revision"], "fx": fx, "day": now.date().isoformat()})}
