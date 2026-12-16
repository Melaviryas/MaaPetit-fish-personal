"""Fish-species OCR lookup for the resident catch record."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Literal

from maapetit.agent.file_io import read_json
from maapetit.agent.fish_rarity import (
    ALL_KNOWN_FISH_NAMES,
    CHINESE_FISH_ALIASES,
    ENGLISH_FISH_ALIASES,
    RARE_TIERS,
    normalize_english_ocr_text,
    normalize_fish_lookup_name,
    resolve_fish_rarity,
    resolve_truncated_fish_name,
)
from maapetit.paths import app_root

CreatureKind = Literal["fish"]

ALL_CREATURE_KINDS: tuple[CreatureKind, ...] = ("fish",)

_MATERIAL_CATEGORY_TO_KIND: dict[str, CreatureKind] = {
    "aquatic": "fish",
}

_QUALITY_TO_RARITY: dict[int, str] = {
    3: "gold",
    2: "purple",
    1: "normal",
    0: "normal",
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

ALL_ENGLISH_CREATURE_ALIASES: dict[str, str] = {
    **ENGLISH_FISH_ALIASES,
}


@dataclass(frozen=True)
class CreatureEntry:
    name: str
    kind: CreatureKind
    rarity: str


def _load_catalog(root: Path | None = None) -> dict[str, CreatureEntry]:
    entries: dict[str, CreatureEntry] = {}

    # 1. Seed all known fish from `fish_rarity.py` (includes seasonal/extra fish).
    for fish_name in ALL_KNOWN_FISH_NAMES:
        rarity = resolve_fish_rarity(fish_name) or "normal"
        entries[fish_name] = CreatureEntry(name=fish_name, kind="fish", rarity=rarity)

    # 2. Load authoritative fish entries only from material_prices.json.
    base = Path(root) if root is not None else app_root()
    price_path = base / "resource" / "data" / "material_prices.json"
    raw = read_json(price_path, default=None)
    items = raw.get("items") if isinstance(raw, dict) else raw
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = _MATERIAL_CATEGORY_TO_KIND.get(str(item.get("category") or ""))
            if kind is None:
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            raw_q = item.get("quality")
            try:
                q_int = int(raw_q) if raw_q is not None else 0
            except (TypeError, ValueError):
                q_int = 0
            rarity = _QUALITY_TO_RARITY.get(q_int, "normal")
            if kind == "fish":
                rarity = resolve_fish_rarity(name, rarity) or rarity
            entries[name] = CreatureEntry(name=name, kind=kind, rarity=rarity)

    return entries


_CATALOG: dict[str, CreatureEntry] = _load_catalog()

FISH_CREATURE_NAMES: frozenset[str] = frozenset(
    name for name, entry in _CATALOG.items() if entry.kind == "fish"
)
ALL_KNOWN_CREATURE_NAMES: frozenset[str] = frozenset(_CATALOG.keys())

_SAFE_LONG_CHINESE_CREATURE_ALIASES: dict[str, str] = {
    alias: target
    for alias, target in CHINESE_FISH_ALIASES.items()
    if len(alias) >= 3 and target in _CATALOG
}

_ENGLISH_CREATURE_PATTERN = "|".join(
    re.escape(alias) for alias in sorted(ALL_ENGLISH_CREATURE_ALIASES, key=len, reverse=True)
)
_ENGLISH_CREATURE_EXACT_RE = (
    re.compile(rf"\b(?P<name>{_ENGLISH_CREATURE_PATTERN})\b")
    if _ENGLISH_CREATURE_PATTERN
    else None
)


def normalize_creature_lookup_name(name: str | None) -> str:
    """Normalize a Chinese, zh-TW, or English creature label to its canonical key."""
    raw = str(name or "").strip()
    if not raw:
        return ""
    if raw in _CATALOG:
        return raw
    english_key = normalize_english_ocr_text(raw)
    if english_key:
        en_hit = ALL_ENGLISH_CREATURE_ALIASES.get(english_key)
        if en_hit and en_hit in _CATALOG:
            return en_hit
    fish_norm = normalize_fish_lookup_name(raw)
    if fish_norm in _CATALOG:
        return fish_norm
    return raw


def lookup_creature(
    name: str | None,
    *,
    allowed_kinds: Collection[CreatureKind] | None = None,
) -> CreatureEntry | None:
    """Look up a creature in the fishing recognition catalog."""
    norm = normalize_creature_lookup_name(name)
    if not norm:
        return None
    entry = _CATALOG.get(norm)
    if entry is None:
        return None
    if allowed_kinds is not None and entry.kind not in allowed_kinds:
        return None
    return entry


def resolve_creature_rarity(
    name: str | None,
    observed_rarity: str | None = None,
) -> str | None:
    """Resolve rarity (`gold` | `purple` | `normal`) from catalog or runtime toast color."""
    entry = lookup_creature(name)
    if entry is not None:
        return entry.rarity
    obs = str(observed_rarity or "").strip().lower()
    if obs in ("gold", "purple", "normal"):
        return obs
    if obs in RARE_TIERS:
        return obs
    return None


def resolve_truncated_creature_name(
    raw_name: str,
    *,
    observed_rarity: str | None = None,
    allowed_kinds: Collection[CreatureKind] | None = None,
) -> CreatureEntry | None:
    """Resolve an edge-clipped toast OCR fragment when it maps uniquely to one species."""
    cleaned = normalize_creature_lookup_name(raw_name)
    if cleaned in _CATALOG:
        entry = _CATALOG[cleaned]
        if allowed_kinds is None or entry.kind in allowed_kinds:
            return entry
        return None

    # Reuse the fish-specific heuristic when fish are allowed.
    if allowed_kinds is None or "fish" in allowed_kinds:
        fish_hit = resolve_truncated_fish_name(raw_name, observed_rarity=observed_rarity)
        if fish_hit is not None and fish_hit in _CATALOG:
            entry = _CATALOG[fish_hit]
            return entry

    if len(cleaned) < 2 or not _CJK_RE.search(cleaned):
        return None

    pool = [
        entry
        for entry in _CATALOG.values()
        if allowed_kinds is None or entry.kind in allowed_kinds
    ]
    obs = str(observed_rarity or "").strip().lower()
    if obs in ("gold", "purple", "normal"):
        narrowed = [entry for entry in pool if entry.rarity == obs]
        if narrowed:
            pool = narrowed

    suffix_matches = [entry for entry in pool if entry.name.endswith(cleaned)]
    if len(suffix_matches) == 1:
        return suffix_matches[0]
    prefix_matches = [entry for entry in pool if entry.name.startswith(cleaned)]
    if len(prefix_matches) == 1 and not suffix_matches:
        return prefix_matches[0]
    return None


def match_known_creature_at_tail(
    text: str,
    *,
    allowed_kinds: Collection[CreatureKind] | None = None,
) -> CreatureEntry | None:
    """Match an official creature name (or alias) anchored at the tail of `text`."""
    body = text.rstrip("。！？!…，,、 \t\r\n\"'”’」』】》）)")
    if len(body) < 2:
        return None
    max_len = min(10, len(body))
    for length in range(max_len, 1, -1):
        entry = lookup_creature(body[-length:], allowed_kinds=allowed_kinds)
        if entry is not None:
            return entry
    return None


def match_known_creature_in_text(
    text: str,
    *,
    prefer_rightmost: bool = True,
    allowed_kinds: Collection[CreatureKind] | None = None,
) -> CreatureEntry | None:
    """Match an official creature name inside `text` (rightmost & longest wins)."""
    if not text:
        return None
    if prefer_rightmost:
        tail_hit = match_known_creature_at_tail(text, allowed_kinds=allowed_kinds)
        if tail_hit is not None:
            return tail_hit
    direct = lookup_creature(text, allowed_kinds=allowed_kinds)
    if direct is not None:
        return direct

    best: tuple[int, int, CreatureEntry] | None = None
    for name, entry in _CATALOG.items():
        if allowed_kinds is not None and entry.kind not in allowed_kinds:
            continue
        pos = text.rfind(name) if prefer_rightmost else text.find(name)
        if pos < 0:
            continue
        end_pos = pos + len(name)
        score = (end_pos, len(name)) if prefer_rightmost else (len(name), -pos)
        if best is None or score > (best[0], best[1]):
            best = (score[0], score[1], entry)

    for alias, target in _SAFE_LONG_CHINESE_CREATURE_ALIASES.items():
        entry = _CATALOG.get(target)
        if entry is None:
            continue
        if allowed_kinds is not None and entry.kind not in allowed_kinds:
            continue
        pos = text.rfind(alias) if prefer_rightmost else text.find(alias)
        if pos < 0:
            continue
        end_pos = pos + len(alias)
        score = (end_pos, len(alias)) if prefer_rightmost else (len(alias), -pos)
        if best is None or score > (best[0], best[1]):
            best = (score[0], score[1], entry)

    return best[2] if best is not None else None


def match_english_creature_in_text(
    text: str,
    *,
    allowed_kinds: Collection[CreatureKind] | None = None,
) -> CreatureEntry | None:
    """Match an English creature name in OCR text (longest/rightmost match)."""
    if not text or _ENGLISH_CREATURE_EXACT_RE is None:
        return None
    normalized = normalize_english_ocr_text(text)
    if not normalized:
        return None
    direct = ALL_ENGLISH_CREATURE_ALIASES.get(normalized)
    if direct:
        entry = _CATALOG.get(direct)
        if entry is not None and (allowed_kinds is None or entry.kind in allowed_kinds):
            return entry
    best: CreatureEntry | None = None
    for match in _ENGLISH_CREATURE_EXACT_RE.finditer(normalized):
        target = ALL_ENGLISH_CREATURE_ALIASES.get(match.group("name"))
        if not target:
            continue
        entry = _CATALOG.get(target)
        if entry is not None and (allowed_kinds is None or entry.kind in allowed_kinds):
            best = entry
    return best
