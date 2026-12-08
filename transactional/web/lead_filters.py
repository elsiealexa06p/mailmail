"""Lead-Upload-Filter: ccTLD-Dropper + Bad-Keyword-Sorter.

Zwei opt-in Filter, die vor dem Import auf eine Liste von E-Mails
losgehen. Beide sind bewusst konservativ im Default und lassen
alles Generische durch.

Verwendung::

    kept, stats = apply_filters(
        emails,
        filter_non_de=True,
        filter_bad_kw=True,
        extra_bad_kw=None,
    )
    # stats = {"dropped_tld": N, "dropped_kw": M, "kept": K}
"""
from __future__ import annotations
from typing import Iterable, Optional, Tuple


# 2-Buchstaben-TLDs, die trotz ihrer ccTLD-Natur global genutzt
# werden — also NICHT rausfiltern.
KEEP_2L_TLDS = frozenset({
    "de",          # explizit gewünscht
    "eu",          # EU-weit, keinem Land eindeutig zugeordnet
    "co", "io", "me", "tv", "fm", "ai", "cc", "ly",  # global/branding
})


# Substrings, die im lokalen Teil (vor dem @) oder der ganzen
# Adresse auf Rollen-/Abuse-/Datenschutz-Postfächer hindeuten.
# Kleinbuchstaben-Vergleich, Case-insensitive.
DEFAULT_BAD_SUBSTRINGS: Tuple[str, ...] = (
    "spam",
    "nospam",
    "antispam",
    "anti-spam",
    "datenschutz",
    "dsgvo",
    "gdpr",
    "privacy",
    "abuse",
    "postmaster",
    "webmaster",
    "hostmaster",
    "noreply",
    "no-reply",
    "beschwerde",
    "complaint",
    "legal",
    "compliance",
)


def is_non_de_cc_tld(email: str) -> bool:
    """True wenn die TLD eine ccTLD ist, die nicht in KEEP_2L_TLDS steht.

    Generische TLDs (.com, .net, .org, .info, .online, .shop, .eu, ...)
    werden als neutral behandelt und bleiben drin — die Herkunft
    lässt sich an ihnen nicht ablesen.
    """
    if "@" not in email or "." not in email:
        return False
    tld = email.rsplit(".", 1)[-1].lower().strip()
    if len(tld) != 2:
        return False
    return tld not in KEEP_2L_TLDS


def has_bad_keyword(email: str,
                    extra: Optional[Iterable[str]] = None) -> bool:
    """True wenn irgendein Substring aus DEFAULT_BAD_SUBSTRINGS (plus
    optional `extra`) in der Adresse vorkommt. Vergleich case-insensitive.

    Die ganze E-Mail wird geprüft (Local-Part + Domain), damit
    z. B. `info@datenschutz-mustermann.de` auch gekickt wird — das
    ist meistens ein DSGVO-Beauftragter.
    """
    if not email:
        return False
    e = email.lower()
    for kw in DEFAULT_BAD_SUBSTRINGS:
        if kw in e:
            return True
    if extra:
        for kw in extra:
            k = (kw or "").strip().lower()
            if k and k in e:
                return True
    return False


def apply_filters(emails: Iterable[str], *,
                  filter_non_de: bool = False,
                  filter_bad_kw: bool = False,
                  extra_bad_kw: Optional[Iterable[str]] = None
                  ) -> Tuple[list, dict]:
    """Wendet beide Filter in dieser Reihenfolge an: Bad-Keyword zuerst
    (so dass ein `spam@…` auch dann rausgeht, wenn es eine .de-Adresse
    ist), dann ccTLD. Rückgabe: (kept_emails, stats_dict).
    """
    extra_list = list(extra_bad_kw) if extra_bad_kw else []
    kept = []
    dropped_tld = 0
    dropped_kw = 0
    for e in emails:
        if filter_bad_kw and has_bad_keyword(e, extra_list):
            dropped_kw += 1
            continue
        if filter_non_de and is_non_de_cc_tld(e):
            dropped_tld += 1
            continue
        kept.append(e)
    return kept, {
        "dropped_tld": dropped_tld,
        "dropped_kw": dropped_kw,
        "kept": len(kept),
    }
