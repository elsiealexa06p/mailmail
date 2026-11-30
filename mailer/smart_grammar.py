"""Smart German grammar helpers that run AFTER macro resolution but BEFORE
MIME build.

Problem solved: {Satz1} is a user-defined macro pool whose entries are
written as standalone sentences starting with a capital letter
(``Wir freuen uns Ihnen...``). When a template renders that sentence
RIGHT AFTER a formal salutation (``Sehr geehrte Damen und Herren,``), the
continuation must grammatically start lowercase (``…, wir freuen uns…``).
When the same macro lands somewhere without a salutation in front, the
uppercase start is the correct form.

Doing this by hand would mean maintaining two parallel pools or sprinkling
``%cont%`` markers; instead we fix the common case automatically: on opt-in
(the campaign's ``grammar_smart`` flag), a regex sweeps the assembled HTML
and lowercases the first letter of the word that follows a salutation line.

Edge cases the scanner knows about:
  * Höflichkeits-Pronomen keep their capital even after a salutation —
    ``Sehr geehrte …, Ihr Angebot interessiert mich.`` stays Ihr, not ihr.
  * The salutation must end with a comma (or ":" / ";") before whitespace
    — otherwise it isn't a continuation, it's just a phrase.
  * Arbitrary HTML between the comma and the first letter is tolerated
    (``…Herren,</p><p> wir …``) because htmlgen puts {Satz1} in its own
    <p> tag.

If the regex doesn't match anything, the html is returned unchanged.
"""
from __future__ import annotations

import re


# Keep these words capitalised even when they immediately follow a salutation —
# they are the formal / polite pronouns German business email relies on, plus
# the Du/Ihr family for the handful of templates that greet informally.
_KEEP_CAPITALISED = frozenset({
    # Sie-form (Höflichkeit)
    "Sie", "Ihnen",
    "Ihr", "Ihre", "Ihrem", "Ihren", "Ihrer", "Ihres",
    # Du-form (informal)
    "Du", "Dir", "Dich",
    "Dein", "Deine", "Deinem", "Deinen", "Deiner", "Deines",
    # Ihr-form (informal plural / alt-deutsch)
    "Euer", "Eure", "Eurem", "Euren", "Eurer", "Eures",
    "Euch",
})


# Anatomy of the regex (groups):
#   1 — the salutation phrase (Sehr geehrte … / Guten Tag … / Hallo … / Liebe[r] …)
#   2 — the separator: a comma/colon/semicolon + any whitespace / inline HTML
#   3 — the first UPPERCASE letter that starts the continuation
#   4 — the rest of that first word (needed to spot polite pronouns)
#
# Narrow by design — a false positive here would butcher a legitimate
# uppercase word in running text.
_NAME = r"[A-ZÄÖÜ][\wÄÖÜäöüß\-]*"  # proper noun / surname fragment
_SALUTATION_ALT = (
    r"(?:Sehr\s+geehrte[r]?\s+"
    r"(?:Damen\s+und\s+Herren|Herr[n]?(?:\s+" + _NAME + r")?|Frau(?:\s+" + _NAME + r")?|Herren|Damen))"
    r"|(?:Guten\s+(?:Morgen|Tag|Abend)(?:\s+" + _NAME + r"){0,2})"
    r"|(?:Hallo(?:\s+" + _NAME + r")?)"
    r"|(?:Liebe[r]?\s+" + _NAME + r"(?:\s+" + _NAME + r")?)"
)
_SALUTATION_RE = re.compile(
    r"(" + _SALUTATION_ALT + r")"
    r"([,:;](?:\s|<[^>]+>|&(?:nbsp|#160|#xA0);)+)"
    r"([A-ZÄÖÜ])"
    r"([a-zäöüßA-ZÄÖÜ\-]*)",
    re.MULTILINE | re.UNICODE,
)


def apply_salutation_lowercase(html: str) -> str:
    """Rewrite the first letter after a salutation to lowercase, unless it
    is a polite / personal pronoun that must stay capitalised.

    Safe no-op when no salutation pattern is found — returns the input
    byte-identical in that case.
    """
    if not html:
        return html

    def _rewrite(match: re.Match) -> str:
        salutation = match.group(1)
        separator  = match.group(2)
        first_char = match.group(3)
        rest_word  = match.group(4)
        word = first_char + rest_word

        # Polite pronouns and personal pronouns keep their capital.
        if word in _KEEP_CAPITALISED:
            return match.group(0)

        # German "ß" has no uppercase. Nothing to worry about on the first
        # char, but leave rest_word untouched regardless.
        return f"{salutation}{separator}{first_char.lower()}{rest_word}"

    return _SALUTATION_RE.sub(_rewrite, html)
