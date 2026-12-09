"""Style-Preset-Loader für den Live-HTML-Generator.

Ein Preset definiert welche Block-VARIANTEN in einer Mail landen
dürfen — über Tag-Regeln pro Block (allow/forbid-Listen). Farbe
bleibt Deine Brand-Primary; der Preset steuert nur die strukturelle
Design-Welt (Minimal vs. Boxed vs. Bold vs. Editorial vs. Dark-Hero).

Preset-Datei: ``htmlgen/presets.yaml``.

Entry-Point in der Engine::

    from .presets import apply_preset_to_cfg
    cfg = apply_preset_to_cfg(cfg, cfg.get("preset"), base_dir)

Das Preset legt cfg["_preset_block_rules"] (dict block→
{allow:set, forbid:set}) und optional cfg["fonts"] an. In
_pick_blocks greift ein zweiter Filter-Pass auf diese Rules.

- preset_name leer / None → Rückgabe ist das Originale cfg.
- "random" → pro Call ein zufälliger Preset.
- unbekannter Name → Warn-Log + Rückgabe des Originals.
"""
from __future__ import annotations
import logging
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

log = logging.getLogger("htmlgen.presets")

_PRESETS_CACHE: Dict[str, Dict[str, Any]] = {}


def _load_presets(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Lädt + cached presets.yaml. Rückgabe: {preset_key: preset_dict}."""
    p = Path(base_dir) if base_dir else Path(__file__).parent
    key = str(p.resolve())
    if key in _PRESETS_CACHE:
        return _PRESETS_CACHE[key]
    yaml_path = p / "presets.yaml"
    presets: Dict[str, Any] = {}
    if yaml_path.is_file():
        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            presets = data.get("presets", {}) or {}
        except Exception as e:
            log.warning("presets.yaml konnte nicht gelesen werden: %s", e)
    _PRESETS_CACHE[key] = presets
    return presets


def list_presets(base_dir: Optional[Path] = None) -> List[Dict[str, str]]:
    """Für UI-Dropdowns. Rückgabe: [{"key","label","description"}, …]."""
    out = []
    for key, p in _load_presets(base_dir).items():
        out.append({
            "key": key,
            "label": p.get("label", key),
            "description": p.get("description", ""),
        })
    return out


def _normalize_rules(block_rules: dict) -> Dict[str, Dict[str, set]]:
    """YAML-Listen → set() für O(1)-Lookup im Filter."""
    out = {}
    for block, rule in (block_rules or {}).items():
        rule = rule or {}
        out[block] = {
            "allow": set(rule.get("allow") or []),
            "forbid": set(rule.get("forbid") or []),
        }
    return out


def apply_preset_to_cfg(cfg: dict,
                        preset_name: Optional[str],
                        base_dir: Optional[Path] = None) -> dict:
    """Mergt das gewählte Preset nicht-destruktiv in cfg und gibt
    die neue cfg zurück. Setzt ``_preset_block_rules`` (dict) und
    optional ``fonts`` (Pool). Farben werden NICHT überschrieben —
    die Brand-Primary bleibt Primary.

    Das Original-cfg wird nicht mutiert.
    """
    if not preset_name:
        return cfg

    presets = _load_presets(base_dir)
    if not presets:
        return cfg

    if preset_name == "random":
        chosen_key = random.choice(list(presets.keys()))
    elif preset_name in presets:
        chosen_key = preset_name
    else:
        log.warning("Unbekanntes Preset %r — ignoriert, falle auf Pool zurück",
                    preset_name)
        return cfg

    preset = presets[chosen_key]
    new_cfg = dict(cfg)

    rules = _normalize_rules(preset.get("block_rules") or {})
    if rules:
        new_cfg["_preset_block_rules"] = rules

    # Optionale Font-Pool-Überschreibung (für Editorial → Serif etc.).
    preset_fonts = preset.get("fonts")
    if preset_fonts:
        new_cfg["fonts"] = list(preset_fonts)

    new_cfg["_applied_preset"] = chosen_key
    return new_cfg


def clear_cache() -> None:
    """Testing / Hot-Reload."""
    _PRESETS_CACHE.clear()
