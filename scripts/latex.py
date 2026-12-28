"""Turn LaTeX accents and simple text commands into plain Unicode, leaving math alone.

arXiv's RSS feed writes Fern\\'andez where its API writes Fernández.
"""
import re
import unicodedata

ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304",
           ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328",
           "r": "\u030a", "d": "\u0323", "b": "\u0331"}
LETTERS = {"ss": "ß", "o": "ø", "O": "Ø", "l": "ł", "L": "Ł", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
           "aa": "å", "AA": "Å", "i": "ı", "j": "ȷ", "dh": "ð", "DH": "Ð", "th": "þ", "TH": "Þ",
           "dj": "đ", "DJ": "Đ"}

MATH = re.compile(r"(\$\$.*?\$\$|\$.*?\$|\\\(.*?\\\)|\\\[.*?\\\])", re.S)
BASE = r"(?:\{\s*(\\[ij]|[A-Za-z])\s*\}|(\\[ij](?![A-Za-z]))\s?|([A-Za-z]))"
SYMBOL_ACCENT = re.compile(r"\\(['`^\"~=.])\s*" + BASE)
LETTER_ACCENT = re.compile(r"\\([uvHckrdb])(?:\s+|(?=[{\\]))" + BASE)
LETTER = re.compile(r"\\(" + "|".join(sorted(LETTERS, key=len, reverse=True)) + r")(?![A-Za-z])(?:\{\}|\s)?")
STYLE = re.compile(r"\\(?:textit|textbf|textsc|texttt|textrm|emph)\s*\{([^{}]*)\}")


def _accent(m):
    base = next(g for g in m.groups()[1:] if g).lstrip("\\")
    return unicodedata.normalize("NFC", base + ACCENTS[m.group(1)])


def _plain(s):
    if "\\" not in s:
        return s
    s = SYMBOL_ACCENT.sub(_accent, s)
    s = LETTER_ACCENT.sub(_accent, s)
    s = LETTER.sub(lambda m: LETTERS[m.group(1)], s)
    s = STYLE.sub(r"\1", s)
    s = re.sub(r"\\([%&#_])", r"\1", s)
    return re.sub(r"\{([^\W\d_A-Za-z])\}", r"\1", s)      # {é} -> é


def to_text(s):
    """Convert everything outside $...$ and the like."""
    parts = MATH.split(s or "")
    return "".join(p if i % 2 else _plain(p) for i, p in enumerate(parts))
