"""Unique module de masquage : à appliquer avant le LLM, MLflow et les journaux.

En cas de doute on masque : un faux positif vaut mieux qu'une fuite.
"""
import re

# Espaces (dont insécables), tirets (dont typographiques), points, barres, soulignés.
_SEP = r"[\s.\-_/\u200b\u2010-\u2015\u2212]"
# Suite d'au moins 13 chiffres, avec jusqu'à 3 séparateurs entre deux chiffres.
_LONG_NUMBER = re.compile(rf"\d(?:{_SEP}{{0,3}}\d){{12,}}")
# Numéros marocains (05, 06, 07, +212) puis tout numéro international en « + ».
_PHONE = re.compile(
    rf"(?<!\d)(?:(?:\+|00){_SEP}?212(?:{_SEP}?\(0\))?{_SEP}{{0,3}}|\(?0)[5-7]\)?"
    rf"(?:{_SEP}{{0,3}}\d){{8}}(?!\d)"
    rf"|\+\d(?:{_SEP}{{0,3}}\d){{7,11}}(?!\d)"
)


def _mask_long(match):
    # Un téléphone en « 00212... » atteint 14 chiffres.
    if _PHONE.fullmatch(match.group()):
        return "[TEL]"
    digits = re.sub(r"\D", "", match.group())
    # Carte : 13 à 19 chiffres. Au-delà : RIB (24 chiffres au Maroc).
    label = "CARTE" if len(digits) <= 19 else "RIB"
    return f"[{label} ****{digits[-4:]}]"


def mask(text):
    """Masque RIB, numéros de carte et téléphones dans un texte."""
    text = _LONG_NUMBER.sub(_mask_long, text)
    return _PHONE.sub("[TEL]", text)


def mask_data(value):
    """Applique mask() à toutes les chaînes d'une structure (dict, liste, tuple)."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, dict):
        return {mask_data(k): mask_data(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(mask_data(v) for v in value)
    return value
