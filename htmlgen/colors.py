"""Color utilities — lighten/darken hex colors, auto-derive palettes."""


def lighten_color(hex_color: str, amount: float = 0.85) -> str:
    """Lighten a hex color by blending it toward white.

    amount=0.0 returns the original, amount=1.0 returns pure white.
    Default 0.85 gives a subtle background tint.
    """
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    r = int(r + (255 - r) * amount)
    g = int(g + (255 - g) * amount)
    b = int(b + (255 - b) * amount)
    return f"#{r:02x}{g:02x}{b:02x}"


def darken_color(hex_color: str, amount: float = 0.3) -> str:
    """Darken a hex color by blending it toward black."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    r = int(r * (1 - amount))
    g = int(g * (1 - amount))
    b = int(b * (1 - amount))
    return f"#{r:02x}{g:02x}{b:02x}"


# ---------------------------------------------------------------------------
# Logo/background collision check (Phase 3)
# ---------------------------------------------------------------------------
# Max-channel |ΔR|,|ΔG|,|ΔB| zwischen zwei hex-Farben. Billiger als
# HSV und für den in config.yaml ausgelieferten Blau-Pool auf eine
# Reihe realistischer Logo-Farben kalibriert (R2-Verifikations-Matrix):
#   thr=40 → zu lasch (deep-blue Logo passiert noch gegen #005eb8)
#   thr=60 → clean (blaue Logos werden gegen blauen Primary gefiltert,
#            Nicht-Blau behält den vollen Pool)
#   thr=80 → identisch zu 60 auf dem ausgelieferten Pool
# 60 ist der Ship-Default. Über 90 kollidieren mittel-gesättigte
# Farben untereinander und der Fallback feuert permanent.
LOGO_COLLISION_THRESHOLD = 60


def _hex_to_rgb(hex_color: str):
    """Parse '#rrggbb' / '#rgb'. Return None on anything unparseable,
    damit der Caller das als "no color known" (voller Pool, kein
    Filter) behandeln kann."""
    if not hex_color or not isinstance(hex_color, str):
        return None
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return None


def color_distance(a: str, b: str) -> int:
    """Max-channel |ΔR|,|ΔG|,|ΔB|. Gibt 999 zurück wenn eine Seite
    unparseable ist — bewusst größer als jede reale Distanz, damit
    ein kaputter Logo-Farbwert nie ausversehen einen sauberen Pool-
    Eintrag rausfiltert."""
    ra, rb = _hex_to_rgb(a), _hex_to_rgb(b)
    if ra is None or rb is None:
        return 999
    return max(abs(ra[0] - rb[0]), abs(ra[1] - rb[1]), abs(ra[2] - rb[2]))


def filter_pool_by_collision(pool, logo_color: str,
                              threshold: int = LOGO_COLLISION_THRESHOLD):
    """Pool-Einträge zurückgeben, deren Distanz zu logo_color >= threshold
    ist. Würde der Filter den Pool leer räumen, kommt der Original-Pool
    unverändert zurück — 'wrong-color-background' schlägt 'keine Mail
    generiert' (verhindert den R1-Silent-Fallback-Bug, wo ein 1-Element-
    Primary-Pool auf [] geschrumpft würde und random.choice([]) einen
    IndexError wirft, den der generate-time except schluckt).

    Nicht-Listen (einzelner String) werden unverändert durchgereicht.
    """
    if not logo_color or not isinstance(pool, list) or not pool:
        return pool
    kept = [c for c in pool if color_distance(c, logo_color) >= threshold]
    return kept or pool
