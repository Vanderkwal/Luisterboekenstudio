"""Extra tekstopkuis voor ClonEpub: voetnoten weghalen en getallen uitschrijven (Engels)."""
import re


def strip_notes(soup):
    """Verwijder voetnoot-/eindnootblokken en verwijscijfers uit een EPUB-pagina."""
    for tag in soup.find_all(True):
        if getattr(tag, "decomposed", False):
            continue
        role = tag.get("role") or ""
        etype = tag.get("epub:type") or tag.get("type") or ""
        if isinstance(role, list):
            role = " ".join(role)
        if isinstance(etype, list):
            etype = " ".join(etype)
        if re.search(r"doc-(endnotes?|footnotes?|rearnotes?)", role) or \
           re.search(r"\b(footnotes?|endnotes?|rearnotes?)\b", etype):
            tag.decompose()
    for tag in soup.find_all(["ol", "ul", "div", "aside", "section"]):
        if getattr(tag, "decomposed", False):
            continue
        classes = " ".join(tag.get("class") or [])
        if re.search(r"notes?list|footnotes?|endnotes?", classes, re.I):
            tag.decompose()
    for tag in soup.find_all(["a", "sup", "span"]):
        if getattr(tag, "decomposed", False):
            continue
        role = tag.get("role") or ""
        etype = tag.get("epub:type") or ""
        if "doc-noteref" in str(role) or "noteref" in str(etype) or "doc-backlink" in str(role):
            parent = tag.parent
            tag.decompose()
            if parent is not None and parent.name == "sup" and not parent.get_text(strip=True):
                parent.decompose()
    for sup in soup.find_all("sup"):
        if getattr(sup, "decomposed", False):
            continue
        if re.fullmatch(r"\s*[\[(]?\s*(\d{1,3}|[*†‡§¶]+|[a-z])\s*[\])]?\s*", sup.get_text()):
            sup.decompose()
    strip_bibliography(soup)
    return soup


# Literatuurlijsten, auteursgegevens en copyrightregels van wetenschappelijke boeken (Springer e.a.)
_BIB_CLASS = re.compile(r"^(Bibliography(Wrapper)?|References?|ChapterCopyright|ChapterDOI|AuthorGroup|"
                        r"Affiliations?|ChapterContextInformation|ContextInformation)$", re.I)


def strip_bibliography(soup):
    for tag in soup.find_all(True):
        if getattr(tag, "decomposed", False) or tag.attrs is None:
            continue
        role = str(tag.get("role") or "")
        etype = str(tag.get("epub:type") or "")
        classes = tag.get("class") or []
        if "doc-bibliography" in role or re.search(r"\bbibliography\b", etype) or \
                any(_BIB_CLASS.match(c) for c in classes):
            tag.decompose()
            continue
        # Verwijzing naar de literatuurlijst (bv. het jaartal in "Weber, 1922, p. 5"):
        # vervangen door een merkteken, zodat strip_citations het hele haakje kan weghalen.
        if "doc-biblioref" in role or "biblioref" in etype:
            tag.replace_with(CITE)


CITE = "\ue000"


def strip_citations(text):
    """Haal bronvermeldingen tussen haakjes weg: (cf. Weber, 1922, p. 5; Scott, 2003)."""
    if CITE not in text:
        return text
    for _ in range(3):  # ook geneste haakjes
        text = re.sub(r"\s*[(\[][^()\[\]]*" + CITE + r"[^()\[\]]*[)\]]", "", text)
    text = text.replace(CITE, "")
    text = re.sub(r"\(\s*[,;]?\s*\)", "", text)          # lege haakjes
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def split_long(text, maxlen=160):
    """Knip een te lange zin op natuurlijke rustpunten, zodat de stem niet ontspoort."""
    text = text.strip()
    if len(text) <= maxlen:
        return [text] if text else []
    best = None
    for pat in (r"; ", r": ", r" [–—] ", r", (?=(?:and|but|or|which|while|whereas|so|because|although|that|who|where|when) )", r", "):
        kandidaten = [m.end() for m in re.finditer(pat, text) if 40 <= m.end() <= len(text) - 30]
        if kandidaten:
            best = min(kandidaten, key=lambda k: abs(k - len(text) / 2))
            break
    if best is None:
        spaties = [m.start() for m in re.finditer(" ", text) if 40 <= m.start() <= len(text) - 30]
        if not spaties:
            return [text]
        best = min(spaties, key=lambda k: abs(k - len(text) / 2))
    return split_long(text[:best], maxlen) + split_long(text[best:], maxlen)


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")]


def _below_1000(n):
    words = []
    if n >= 100:
        words.append(_ONES[n // 100] + " hundred")
        n %= 100
        if n:
            words.append("and")
    if n >= 20:
        words.append(_TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else ""))
    elif n > 0 or not words:
        words.append(_ONES[n])
    return " ".join(words)


def number_to_words(n):
    n = int(n)
    if n < 0:
        return "minus " + number_to_words(-n)
    if n < 1000:
        return _below_1000(n)
    parts = []
    for value, name in _SCALES:
        if n >= value:
            parts.append(_below_1000(n // value) + " " + name)
            n %= value
    if n:
        parts.append(("and " if n < 100 else "") + _below_1000(n))
    return " ".join(parts)


def year_to_words(y):
    y = int(y)
    if 2000 <= y <= 2009:
        return "two thousand" + ("" if y == 2000 else " " + _ONES[y - 2000])
    hi, lo = divmod(y, 100)
    if lo == 0:
        return _below_1000(hi) + " hundred"
    if lo < 10:
        return _below_1000(hi) + " oh " + _ONES[lo]
    return _below_1000(hi) + " " + _below_1000(lo)


_ORD_IRREG = {"one": "first", "two": "second", "three": "third", "five": "fifth",
              "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def ordinal_words(n):
    w = number_to_words(n)
    head, sep, last = w.rpartition(" ")
    pre, dash, unit = last.rpartition("-")
    if unit in _ORD_IRREG:
        unit = _ORD_IRREG[unit]
    elif unit.endswith("y"):
        unit = unit[:-1] + "ieth"
    else:
        unit += "th"
    return head + sep + pre + dash + unit


def _plural(word):
    return word[:-1] + "ies" if word.endswith("y") else word + "s"


def _decimal_words(s):
    s = s.replace(",", "")
    if "." in s:
        whole, frac = s.split(".", 1)
        return number_to_words(whole or 0) + " point " + " ".join(_ONES[int(d)] for d in frac)
    return number_to_words(s)


_CURRENCY = {"$": ("dollar", "dollars"), "£": ("pound", "pounds"), "€": ("euro", "euros")}


def _currency(m):
    sym, amount, scale = m.group(1), m.group(2), m.group(3)
    one, many = _CURRENCY[sym]
    words = _decimal_words(amount)
    if scale:
        return f"{words} {scale.lower()} {many}"
    return f"{words} {one if amount in ('1', '1.00') else many}"


def normalize_numbers(text):
    """Schrijf getallen in Engelse tekst uit zodat de stem ze vloeiend uitspreekt."""
    if not re.search(r"\d", text):
        return text
    text = re.sub(r"([$£€])\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(million|billion|trillion|thousand)\b)?",
                  _currency, text, flags=re.I)
    text = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?%", lambda m: _decimal_words(m.group(1)) + " percent", text)
    text = re.sub(r"\b(1[1-9]|20)(\d)0s\b",
                  lambda m: year_to_words(m.group(1) + m.group(2) + "1").rsplit(" ", 1)[0] + " "
                  + _plural(_TENS[int(m.group(2))]) if m.group(2) != "0"
                  else ("two thousands" if m.group(1) == "20" else _below_1000(int(m.group(1))) + " hundreds"), text)
    text = re.sub(r"['’]([2-9])0s\b", lambda m: _plural(_TENS[int(m.group(1))]), text)
    text = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: ordinal_words(m.group(1)), text)
    text = re.sub(r"\b(1[1-9]\d\d|20\d\d)\s?[–-]\s?(\d{2,4})\b",
                  lambda m: m.group(1) + " to " + (m.group(1)[:2] + m.group(2) if len(m.group(2)) == 2 else m.group(2)),
                  text)
    text = re.sub(r"(?<![\d.,])\b(1[1-9]\d\d|20\d\d)\b(?![.,]\d)", lambda m: year_to_words(m.group(1)), text)
    text = re.sub(r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+\.\d+\b", lambda m: _decimal_words(m.group(0)), text)
    text = re.sub(r"\b\d{1,15}\b", lambda m: number_to_words(m.group(0)), text)
    return text
