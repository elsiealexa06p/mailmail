"""Style-Preset-Loader für den Live-HTML-Generator.

Ein Preset ist ein fixes Bündel aus Farbpalette + Fonts, das die
engine statt der globalen Pools nutzt — gegen den "zu wild
zusammengewürfelt"-Look. Blöcke, Layout und Logo-Variante rotieren
weiter, nur die Design-Welt bleibt pro Mail konsistent.

Preset-Datei: ``htmlgen/presets.yaml`` (siehe dort).

Entry-Point in der Engine::

    from .presets import apply_preset_to_cfg
    cfg = apply_preset_to_cfg(cfg, cfg.get("preset"), base_dir)

- preset_name leer / ``None`` → Rückgabe ist das Originale cfg.
- preset_name == ``"random"`` → ein Preset wird pro Call zufällig
  gezogen (also pro Send ein anderer Look).
- unbekannter Name → Warn-Log + Rückgabe des Originals.
"""
from __future__ import annotations
import logging
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .colors import lighten_color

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


def _resolve_light_bg(colors: dict, lighten_amount: float) -> None:
    light = colors.get("light_accent_bg", "auto")
    if light == "auto":
        primaries = colors.get("primary", ["#005eb8"])
        base = primaries[0] if isinstance(primaries, list) else primaries
        colors["light_accent_bg"] = [lighten_color(base, lighten_amount)]


def apply_preset_to_cfg(cfg: dict,
                        preset_name: Optional[str],
                        base_dir: Optional[Path] = None) -> dict:
    """Mergt das gewählte Preset nicht-destruktiv in cfg und gibt
    die neue cfg zurück. Preset überschreibt ``colors`` und ``fonts``
    komplett; alle anderen Felder bleiben wie im Original.

    Das Original-cfg wird NICHT mutiert — der Rückgabewert ist eine
    flache Kopie mit ersetzten Feldern.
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

    # Colors: Preset-Werte komplett übernehmen, light_accent_bg "auto"
    # auflösen gegen den ERSTEN primary des Presets.
    preset_colors = dict(preset.get("colors") or {})
    _resolve_light_bg(preset_colors, new_cfg.get("lighten_amount", 0.85))
    new_cfg["colors"] = preset_colors

    # Fonts: Preset-Pool übernehmen; wenn Preset keinen hat, Original behalten.
    preset_fonts = preset.get("fonts")
    if preset_fonts:
        new_cfg["fonts"] = list(preset_fonts)

    # Für Logging / nachgelagerte Features (Collision-Check).
    new_cfg["_applied_preset"] = chosen_key
    return new_cfg


def clear_cache() -> None:
    """Testing / Hot-Reload."""
    _PRESETS_CACHE.clear()
