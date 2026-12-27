"""Składanie tekstu (małe litery, bez ogonków) i zapytania do FTS5."""
import re
import unicodedata


class _Fold(dict):
    def __missing__(self, code):
        c = chr(code)
        base = unicodedata.normalize("NFD", c)[0].lower()
        out = {"ł": "l", "ø": "o", "đ": "d"}.get(base, base)
        out = out[0]                       # zawsze 1:1, żeby pozycje się zgadzały
        self[code] = out
        return out


_FOLD = _Fold()
WORD = re.compile(r"[^\W_]+")
SYGN = re.compile(r"\b(?:[IVX]{1,5}\s+[A-Z]{1,4}(?:/[A-Z][a-z]{1,2})?|[A-Z]{2,4}/[A-Z][a-z]{1,2})\s+\d{1,6}/\d{2,4}\b")
SYGN_Q = re.compile(r"\s*(?:[ivx]{1,5}\s+[a-z]{1,4}(?:/[a-z]{1,3})?|[a-z]{2,4}/[a-z]{1,3})\s+\d{1,6}/\d{2,4}\s*", re.I)
_END = sorted("ami ach ego emu ymi imi owi iem om em ow ej ym im ie y i a e o u".split(),
              key=len, reverse=True)


def fold(s):
    return s.translate(_FOLD)


def norm_sygn(s):
    return re.sub(r"\s+", " ", s or "").strip().upper()


def stem(w):
    """Obcina końcówkę fleksyjną; resztę załatwia wyszukiwanie po początku słowa."""
    if len(w) < 5 or not w.isalpha():
        return w, False
    for e in _END:
        if w.endswith(e) and len(w) - len(e) >= 4:
            return w[:-len(e)], True
    return w, True


def parse(q, inflect=True):
    """-> (zapytanie FTS5 | None, lista [[(token, prefiks)]] do podświetleń)"""
    groups, neg, marks = [[]], [], []
    for m in re.finditer(r'(-?)"([^"]*)"?|(\S+)', q):
        if m.group(3) is not None:
            raw = m.group(3)
            if raw.upper() in ("LUB", "OR", "|"):
                if groups[-1]:
                    groups.append([])
                continue
            if raw.upper() in ("AND", "ORAZ"):
                continue
            minus = raw.startswith("-") and len(raw) > 1
            exact, star = False, raw.endswith("*")
        else:
            raw, minus, exact, star = m.group(2), bool(m.group(1)), True, False
        toks = WORD.findall(fold(raw))
        if not toks:
            continue
        term = []
        for i, t in enumerate(toks):
            last = i == len(toks) - 1
            if star and last:
                term.append((t, True))
            elif inflect and not exact and len(toks) == 1:
                term.append(stem(t))
            else:
                term.append((t, False))
        fts = " + ".join(f'"{t}"' for t, _ in term) + ("*" if term[-1][1] else "")
        if minus:
            neg.append(fts)
        else:
            groups[-1].append(fts)
            marks.append(term)
    groups = [g for g in groups if g]
    if not groups:
        return None, []
    expr = " OR ".join("(" + " AND ".join(f"({t})" for t in g) + ")" for g in groups)
    if neg:
        expr = f"({expr}) NOT (" + " OR ".join(f"({n})" for n in neg) + ")"
    return expr, marks


def mark_regex(marks):
    # luźne "1" czy "§" w przepisie znajdują się wszędzie, nie warto ich malować
    marks = [t for t in marks if len(t) > 1 or len(t[0][0]) > 2] or marks
    if not marks:
        return None
    alts = []
    for term in marks:
        p = r"[\W_]+".join(re.escape(t) for t, _ in term)
        alts.append(p + (r"[^\W_]*" if term[-1][1] else ""))
    alts.sort(key=len, reverse=True)
    return re.compile(r"(?<![^\W_])(?:" + "|".join(alts) + r")(?![^\W_])")
