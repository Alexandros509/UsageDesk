"""In-memory message lookup without a desktop runtime."""

from .i18n_catalog import EN

_language = "ko"


def set_language(value):
    global _language
    _language = value if value in ("ko", "en") else "ko"


def language():
    return _language


def tr(source, **values):
    text = EN.get(source, source) if _language == "en" else source
    return text.format(**values) if values else text
