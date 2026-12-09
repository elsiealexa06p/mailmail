"""Core engine — assemble layout + blocks into finished HTML templates."""

import re
import random
from pathlib import Path
from .config import load_config
from .constraints import parse_tags, check_constraints
from .placeholders import resolve_engine_placeholders, apply_placeholder_mapping

_BASE = Path(__file__).parent
MAX_RETRIES = 200
BLOCK_NAMES = ["logo", "referenz", "satz", "hinweis", "frist", "link", "gruss", "footer"]

# ---------------------------------------------------------------------------
# Opt-in block-order shuffle (TEST-mode)
# ---------------------------------------------------------------------------
# All 23 layouts hard-code the same vertical order
#   logo → referenz → satz → hinweis → frist → link → gruss → footer
# which gives every generated template the same structural signature.
# A classifier can train on exactly that. This regex finds the four middle
# TRs that carry the body content (satz / hinweis / frist / link) when a
# layout follows the common "one placeholder per <tr><td>" convention —
# 21 / 23 layouts do. The remaining two (two-column-foot, sidebar-accent)
# don't match, and the helper then returns the layout unchanged so nothing
# ever renders broken.
_MID_TR_RE = re.compile(
    r'<tr[^>]*>\s*<td[^>]*>\s*\{BLOCK_(SATZ|HINWEIS|FRIST|LINK)\}\s*</td>\s*</tr>',
    re.IGNORECASE,
)

# Blocks that must NOT land in the first or second position of the middle
# rows. A CTA before the body paragraph has no information to reference —
# so LINK is pushed to position 3 or 4. Add more here if other blocks
# ever need the same constraint.
_MUST_BE_LATE = {'LINK'}


def _shuffle_middle_tr_blocks(layout_html: str,
                              rng: random.Random | None = None) -> str:
    """Permute the four middle <tr> rows (satz / hinweis / frist / link) in
    place. Logo, referenz, gruss and footer stay where they are so the
    "corporate letter" skeleton still reads top-down.

    Constraint: {LINK} may never sit in position 1 or 2 — a CTA with no
    body paragraph above it reads as "click this, no context" and defeats
    the plausibility of the mail. The link row lands in position 3 or 4.

    If any of the four middle rows is missing from the layout (or doesn't
    follow the one-per-TR convention) the layout is returned unchanged.
    """
    r = rng or random
    matches = list(_MID_TR_RE.finditer(layout_html))
    if len(matches) != 4:
        return layout_html
    seen = {m.group(1).upper() for m in matches}
    if seen != {'SATZ', 'HINWEIS', 'FRIST', 'LINK'}:
        return layout_html  # partial / duplicate — bail safely

    # Full-entropy shuffle of all four rows, then correct any _MUST_BE_LATE
    # block that landed too early. For the 4-block / 1-late-block case
    # this yields 12 of 4! = 24 possible permutations — half the raw
    # variation but every outcome has a body paragraph above the CTA.
    tagged = [(m.group(1).upper(), layout_html[m.start():m.end()]) for m in matches]
    r.shuffle(tagged)
    late_positions = list(range(2, len(tagged)))  # 2 .. n-1 are "late enough"
    for i in range(2):
        if tagged[i][0] in _MUST_BE_LATE:
            # Swap into one of the late positions chosen uniformly.
            j = r.choice(late_positions)
            tagged[i], tagged[j] = tagged[j], tagged[i]
            break  # one late block max, no need to re-scan
    permuted = [row for _name, row in tagged]

    # Rebuild without clobbering interstitial whitespace / markup between TRs.
    parts = []
    last = 0
    for m, new_tr in zip(matches, permuted):
        parts.append(layout_html[last:m.start()])
        parts.append(new_tr)
        last = m.end()
    parts.append(layout_html[last:])
    return ''.join(parts)

# A theme constrains the *color personality* of a generated template so
# the footer, frist and link blocks don't drift into three competing
# colour regions. Each entry lists, per block, which variant tags are
# allowed; an empty list means "no constraint".
#
# - clean_light: white-card classic. No red accent in Frist, no dark or
#   coloured Footer, soft Link styles. The look the old engine had.
# - dark_footer: contrast look. Allows the red accent Frist *because*
#   the dark footer balances it; pill/outline Links.
# - primary_band: a band of {pc} somewhere in the layout — Footer keeps
#   to a light or primary-bordered style, Frist stays on the primary
#   side (no red), Link mirrors.
# Per-theme rules for footer / frist / link block selection.
# "allow" is a positive filter (variant must have at least one matching tag),
# "forbid" is a hard negative filter (variant must NOT have any of these).
# forbid wins over allow.
_THEMES = {
    "clean_light": {
        # Calm white-card look. Zurückhaltend — plain Sätze, einfache
        # Grüße, kein has_bg/colored auf mittleren Blocks, kein dark
        # Footer. Header/Logo dezent (border-bottom eher als thick).
        "footer":   {"allow": set(),                     "forbid": {"dark", "colored"}},
        "frist":    {"allow": {"colored", "grey"},       "forbid": {"accent", "yellow"}},
        "link":     {"allow": set(),                     "forbid": {"pill"}},
        "satz":     {"allow": set(),                     "forbid": {"grouped", "has_bg", "darker"}},
        "gruss":    {"allow": {"simple", "em", "bold-name"}, "forbid": {"centered"}},
        "hinweis":  {"allow": {"italic", "border-left"}, "forbid": {"has_bg"}},
        "logo":     {"allow": set(),                     "forbid": {"border-bottom-thick", "border-left-thick"}},
        "referenz": {"allow": {"plain", "bold-label", "letterspaced"}, "forbid": {"has_bg", "colored", "badge"}},
    },
    "dark_footer": {
        # Contrast look. Darker footer paired with the red accent Frist —
        # der Mittelteil darf reichhaltiger sein (grouped, has_bg), Grüße
        # zentriert erlaubt, Referenz auch als Badge.
        "footer":   {"allow": {"dark"},                  "forbid": set()},
        "frist":    {"allow": {"accent", "colored"},     "forbid": {"yellow"}},
        "link":     {"allow": {"pill", "outline"},       "forbid": set()},
        "satz":     {"allow": {"plain", "spaced", "grouped", "border-left"}, "forbid": set()},
        "gruss":    {"allow": set(),                     "forbid": set()},
        "hinweis":  {"allow": {"has_bg", "border-left"}, "forbid": set()},
        "logo":     {"allow": set(),                     "forbid": set()},
        "referenz": {"allow": set(),                     "forbid": set()},
    },
    "primary_band": {
        # Layouts that already paint a {pc} band. Alles bleibt auf der
        # primary-Seite — kein red, kein dark, mittlerer Reichtum.
        "footer":   {"allow": set(),                     "forbid": {"dark"}},
        "frist":    {"allow": {"colored", "grey"},       "forbid": {"accent", "yellow"}},
        "link":     {"allow": set(),                     "forbid": {"pill"}},
        "satz":     {"allow": {"plain", "spaced", "border-left"}, "forbid": {"darker"}},
        "gruss":    {"allow": {"simple", "em", "bold-name", "split"}, "forbid": set()},
        "hinweis":  {"allow": {"border-left", "italic"}, "forbid": {"has_bg"}},
        "logo":     {"allow": set(),                     "forbid": set()},
        "referenz": {"allow": {"plain", "bold-label", "letterspaced", "colored"}, "forbid": {"has_bg"}},
    },
}


def _load_variants(block_name: str, base_dir: Path | None = None) -> list[dict]:
    """Load all HTML variant files for a block."""
    block_dir = (base_dir or _BASE) / "blocks" / block_name
    if not block_dir.is_dir():
        return []

    variants = []
    for f in sorted(block_dir.glob("*.html")):
        content = f.read_text(encoding="utf-8")
        tags = parse_tags(content)
        variants.append({
            "variant": f.stem,
            "tags": tags,
            "html": content,
        })
    return variants


def _load_layouts(base_dir: Path | None = None) -> list[dict]:
    """Load all layout templates."""
    layout_dir = (base_dir or _BASE) / "layouts"
    if not layout_dir.is_dir():
        return []

    layouts = []
    for f in sorted(layout_dir.glob("*.html")):
        content = f.read_text(encoding="utf-8")
        layouts.append({
            "name": f.stem,
            "tags": parse_tags(content),
            "html": content,
        })
    return layouts


def _load_all(base_dir: Path | None = None) -> tuple[dict, list]:
    """Load all block variants and layouts once from disk."""
    base = base_dir or _BASE
    block_variants = {}
    for name in BLOCK_NAMES:
        block_variants[name] = _load_variants(name, base)
    layouts = _load_layouts(base)
    return block_variants, layouts


def _pick_theme(layout: dict) -> str:
    """Choose a color theme. Layouts tagged with `band` (the ones that
    already paint a {pc} region themselves) are locked to primary_band
    so we don't add yet another competing colour region. Others get a
    weighted random pick that mostly stays clean."""
    layout_tags = layout.get("tags", set())
    if "band" in layout_tags:
        return "primary_band"
    if "dark_friendly" in layout_tags:
        # Layouts that visually carry a dark footer well.
        return random.choices(
            ["clean_light", "dark_footer"], weights=[1, 1])[0]
    # Default mix — favour the calm look.
    return random.choices(
        ["clean_light", "dark_footer", "primary_band"],
        weights=[6, 2, 2])[0]


def _filter_by_theme(variants: list, theme: str, block_name: str) -> list:
    """Return variants compatible with the theme for this block.
    Forbid wins over allow; if `allow` is empty there is no positive
    filter (any non-forbidden variant is fine)."""
    rule = _THEMES.get(theme, {}).get(block_name)
    if not rule:
        return variants
    allow, forbid = rule.get("allow", set()), rule.get("forbid", set())

    def ok(v: dict) -> bool:
        tags = v["tags"]
        if forbid and tags & forbid:
            return False
        if allow and not (tags & allow):
            return False
        return True

    keep = [v for v in variants if ok(v)]
    return keep or variants  # fall back rather than fail to generate


def _filter_by_preset(variants: list, preset_rules: dict,
                       block_name: str) -> list:
    """Wie _filter_by_theme, aber über die cfg["_preset_block_rules"]
    aus apply_preset_to_cfg(). Fällt still zurück, wenn der Filter den
    Pool leer räumt — besser ein unpassendes Logo als gar keine Mail.
    """
    rule = (preset_rules or {}).get(block_name)
    if not rule:
        return variants
    allow, forbid = rule.get("allow", set()), rule.get("forbid", set())

    def ok(v: dict) -> bool:
        tags = v["tags"]
        if forbid and tags & forbid:
            return False
        if allow and not (tags & allow):
            return False
        return True

    keep = [v for v in variants if ok(v)]
    return keep or variants


# Intra-Mail-Dichte-Budget: pro Tag max N Blöcke, die ihn tragen.
# Grund: unabhängiges Würfeln lässt sonst z.B. 4 farbige Boxen
# (has_bg) übereinander stapeln oder 3 Vertikal-Balken (border-left)
# parallel — Mail wirkt "overloaded". Die Budgets hier sind weich:
# wenn kein konformer Pick in MAX_RETRIES findet, wird gezielt
# geheilt (überzählige Carrier auf tag-freie Varianten getauscht).
DENSITY_BUDGET = {
    "has_bg":      1,  # max 1 Box mit Hintergrund pro Mail
    "border-left": 1,  # max 1 Vertikal-Akzent
    "border-top":  1,  # max 1 Horizontal-Trenner-Akzent
    "dark":        1,  # max 1 dunkle Fläche (Footer ODER Hero)
    "colored":     2,  # max 2 gefärbte Blöcke insgesamt
    "rounded":     2,  # max 2 rounded-Elemente
}


def _density_violations(selection: dict) -> dict:
    """Pro over-budget tag → Liste der block_names die ihn tragen."""
    out = {}
    for tag, cap in DENSITY_BUDGET.items():
        carriers = [bn for bn, v in selection.items() if tag in v["tags"]]
        if len(carriers) > cap:
            out[tag] = carriers
    return out


def _density_score(selection: dict) -> int:
    """Gesamt-Überschuss aller Density-Violations (0 = perfekt)."""
    return sum(max(0, sum(1 for v in selection.values() if tag in v["tags"]) - cap)
               for tag, cap in DENSITY_BUDGET.items())


def _heal_density(selection: dict, block_variants: dict, theme: str) -> dict:
    """Letzte Instanz wenn RETRIES kein perfektes Ergebnis fand:
    tausche überzählige Carrier gezielt auf tag-freie Varianten."""
    out = dict(selection)
    for tag, cap in DENSITY_BUDGET.items():
        carriers = [bn for bn, v in out.items() if tag in v["tags"]]
        if len(carriers) <= cap:
            continue
        # Alle außer cap-vielen rausswappen. Reihenfolge randomisiert
        # damit nicht immer derselbe Block den Nachteil trägt.
        random.shuffle(carriers)
        for bn in carriers[cap:]:
            pool = block_variants.get(bn, [])
            if theme:
                pool = _filter_by_theme(pool, theme, bn) or pool
            alternates = [v for v in pool if tag not in v["tags"]]
            if alternates:
                out[bn] = random.choice(alternates)
    return out


def _pick_blocks(block_variants: dict, disabled: set, constraints: list,
                  theme: str = "", density: bool = True,
                  preset_rules: dict | None = None) -> dict:
    """Pick one variant per enabled block, respecting constraints,
    (if given) the theme's per-block tag filter, das Intra-Mail-
    Dichte-Budget und (optional) die Preset-Block-Rules."""
    best_selection, best_score = None, 10**9
    for _ in range(MAX_RETRIES):
        selection = {}
        for block_name, variants in block_variants.items():
            if block_name in disabled or not variants:
                continue
            pool = variants
            if theme:
                pool = _filter_by_theme(pool, theme, block_name)
            if preset_rules:
                pool = _filter_by_preset(pool, preset_rules, block_name)
            v = random.choice(pool)
            selection[block_name] = v

        if not check_constraints(selection, constraints):
            continue

        if not density:
            return selection

        score = _density_score(selection)
        if score == 0:
            return selection
        if score < best_score:
            best_selection, best_score = selection, score

    # Fallback: bestes bisher + gezieltes Heilen der Overshoots.
    if best_selection is not None:
        return _heal_density(best_selection, block_variants, theme)
    return selection


def _assemble(cfg: dict, layout: dict, selection: dict) -> str:
    """Assemble a single template from layout + block selection."""
    html = layout["html"]
    for block_name in BLOCK_NAMES:
        placeholder = "{BLOCK_" + block_name.upper() + "}"
        if block_name in selection:
            block_html = selection[block_name]["html"]
            first_line = block_html.split("\n", 1)[0]
            if first_line.strip().startswith("<!--") and "tags:" in first_line.lower():
                block_html = block_html.split("\n", 1)[1] if "\n" in block_html else ""
            html = html.replace(placeholder, block_html)
        else:
            html = html.replace(placeholder, "")

    html = resolve_engine_placeholders(html, cfg)
    html = apply_placeholder_mapping(html, cfg)
    return html


def generate_one(cfg: dict, base_dir: Path | None = None,
                 _cache: tuple | None = None) -> str:
    """Generate a single HTML template string.

    Pass _cache=(block_variants, layouts) to skip disk reads.
    """
    # Style-Preset anwenden (opt-in): wenn cfg["preset"] gesetzt ist,
    # merge Farben + Fonts aus dem gewählten Preset. "random" zieht
    # pro Call ein anderes. cfg wird dabei nicht mutiert.
    preset_name = cfg.get("preset")
    if preset_name:
        from .presets import apply_preset_to_cfg
        cfg = apply_preset_to_cfg(cfg, preset_name, base_dir)

    if _cache:
        block_variants, layouts = _cache
    else:
        block_variants, layouts = _load_all(base_dir)

    chosen_layout_name = cfg.get("layout")
    if chosen_layout_name:
        filtered = [l for l in layouts if l["name"] == chosen_layout_name]
        pick_from = filtered or layouts
    else:
        pick_from = layouts

    if not pick_from:
        raise FileNotFoundError("No layouts found")

    # Phase 3 Logo-Collision-Check (safety-net, unabhängig von ΔRGB).
    # cfg['_logo_color'] ist gesetzt, sobald irgendein Logo der Gruppe
    # eine dominante Farbe gespeichert hat — d.h. diese Kampagne cared
    # über Logo/BG-Kollision. Layouts mit Tag `band` malen {pc}
    # (banner-top, gradient-header, full-bleed, …) oder {footer_bg}
    # (logo-band-dark) direkt hinter {BLOCK_LOGO}, und _pick_theme
    # lockt band-Layouts hart auf 'primary_band' — bringt hier nichts.
    # Rauswerfen damit das gewählte Logo nie auf einer starken
    # Farbfläche landet. Fallback auf vollen Pool wenn kein Non-Band
    # übrig bleibt (cfg['layout'] forciert ein Band-Layout o.ä.).
    if cfg.get("_logo_color") and len(pick_from) > 1:
        _non_band = [l for l in pick_from if "band" not in l.get("tags", set())]
        if _non_band:
            pick_from = _non_band

    layout = random.choice(pick_from)
    blocks_cfg = cfg.get("blocks", {})
    disabled = {name for name, enabled in blocks_cfg.items() if not enabled}
    constraints = cfg.get("constraints", [])

    # Choose a color theme for this template so the footer/frist/link
    # blocks land in one coherent palette instead of three competing
    # colour regions. Can be disabled per config for the old behaviour.
    theme = "" if cfg.get("disable_theme") else _pick_theme(layout)

    # Density-Budget standardmäßig ON; per cfg["density_constraint"]
    # = False abschaltbar (Kampagnen-Override oder config.yaml).
    density = cfg.get("density_constraint", True)
    preset_rules = cfg.get("_preset_block_rules")

    # Phase 3 Logo-Collision-Check (safety-net Layer 2): forbid
    # has_bg Logo-Varianten wenn die Gruppe eine dominante Farbe
    # trägt. Das sind die 5 Varianten (09, 25, batch3_04, batch3_08,
    # batch3_10), die {pc} / {light_bg} direkt hinter dem {Logo}
    # malen. Wird in bestehende Preset-Rules gemerged, damit ein
    # Preset-eigenes forbid in Kraft bleibt. _filter_by_preset fällt
    # auf den vollen Pool zurück wenn die gemergte Regel den Pool
    # leer räumt — selbst ein Preset das nur has_bg-Logo-Varianten
    # whitelisted rendert noch.
    if cfg.get("_logo_color"):
        _logo_rule = dict((preset_rules or {}).get("logo") or {})
        _logo_rule["forbid"] = set(_logo_rule.get("forbid") or set()) | {"has_bg"}
        _logo_rule.setdefault("allow", set())
        preset_rules = dict(preset_rules or {})
        preset_rules["logo"] = _logo_rule
    selection = _pick_blocks(block_variants, disabled, constraints,
                              theme=theme, density=density,
                              preset_rules=preset_rules)

    # Opt-in: break the fixed vertical signature by permuting the four
    # middle rows (satz / hinweis / frist / link). The chosen block
    # variants travel WITH their original slot — SATZ-variant keeps
    # the SATZ styling, it just appears at a different vertical position.
    if cfg.get("shuffle_middle_blocks"):
        layout = {**layout, "html": _shuffle_middle_tr_blocks(layout["html"])}

    return _assemble(cfg, layout, selection)


def generate(config_path: str | Path | None = None,
             count: int | None = None,
             output_dir: str | Path | None = None,
             base_dir: Path | None = None) -> list[Path]:
    """Generate multiple HTML templates and write them to disk."""
    cfg = load_config(config_path)

    count = count or cfg.get("output", {}).get("count", 50)
    output_dir = Path(output_dir or cfg.get("output", {}).get("directory", "./output"))
    pattern = cfg.get("output", {}).get("filename_pattern", "template_{n:04d}.html")

    output_dir.mkdir(parents=True, exist_ok=True)

    cache = _load_all(base_dir)

    written = []
    for i in range(1, count + 1):
        html = generate_one(cfg, base_dir, _cache=cache)
        filename = pattern.format(n=i)
        path = output_dir / filename
        path.write_text(html, encoding="utf-8")
        written.append(path)

    return written
