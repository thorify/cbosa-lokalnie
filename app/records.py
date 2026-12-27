"""Układ pliku NSA: w paczce .tgz leżą pliki .jsonl.gz z dwoma rodzajami rekordów,
sprawami (sygnatura, sąd, organ...) i orzeczeniami (id, metadata, sections).
Łączy je pole `sprawa`."""
import hashlib
import html
import json
import re

from .text import SYGN, fold, norm_sygn

SPRAWA = ("sygnatura", "sad", "data_wplywu", "symbole", "przedmioty", "rodzaj_organu", "sygn_powiazane")
ORZECZENIE = ("sprawa", "sad", "numer", "data_orzeczenia", "rodzaj_orzeczenia", "tresc_wyniku", "posiedzenie",
              "sedziowie", "hasla", "przepisy", "publikacje", "glosy", "konczace")
SECTIONS = [("tezy", "Tezy"), ("sentencja", "Sentencja"), ("uzasadnienie", "Uzasadnienie"), ("odrebne", "Zdanie odrębne")]
RODZAJE = [("uchwal", "Uchwała"), ("wyrok", "Wyrok"), ("postanow", "Postanowienie"), ("zarzadz", "Zarządzenie")]
WYNIKI = [("uchyl", "uchylono"), ("stwierdzono niewazn", "stwierdzono nieważność"), ("oddal", "oddalono"),
          ("odrzuc", "odrzucono"), ("umorz", "umorzono")]


def clean(s, sep=""):
    if s is None:
        return ""
    s = str(s)
    if sep and sep != " " and "\n" not in sep:
        s = s.replace(sep, "\n")
    if "<" in s and re.search(r"<\s*/?\s*(p|br|div|span|b|i|table|td|tr|li|a|strong)\b", s, re.I):
        s = re.sub(r"<\s*(br|/p|/div|/tr|/li)\b[^>]*>", "\n", s, flags=re.I)
        s = re.sub(r"<[a-zA-Z/!][^>]*>", " ", s)
    if "&" in s:
        s = html.unescape(s)
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r" ?\n[ \n]*", "\n", s).strip()


def is_case(r):
    return "sprawa" in r and "sygnatura" in r and "sections" not in r


def is_doc(r):
    return "id" in r and isinstance(r.get("metadata"), dict) and isinstance(r.get("sections"), dict)


def slim_case(r):
    return {k: v for k in SPRAWA if (v := clean(r.get(k)))}


def slim_doc(r):
    """To, co zapisujemy: oczyszczone pola samego orzeczenia, bez danych sprawy."""
    m, sep = r["metadata"], r["metadata"].get("paragraph_separator") or ""
    return {"id": str(r["id"]), "m": {k: v for k in ORZECZENIE if (v := clean(m.get(k)))},
            "s": {k: v for k, v0 in r["sections"].items() if (v := clean(v0, sep))}}


def iso(s):
    m = re.search(r"\d{4}-\d{2}-\d{2}", s)
    return m.group(0) if m else ""


def _pick(table, s):
    s = fold(s)
    return next((v for k, v in table if k in s), "")


def _lista(v, sep="\n"):
    """NSA skleja listy znakiem ~, a pola w środku znakiem ^."""
    return sep.join(x.strip() for x in v.split("~") if x.strip()) if v else v


def _przepisy(v):
    """Dz.U. 2024 nr 0 poz 935^art. 176^Ustawa ...^2024-06-26^Z -> art. 176, Ustawa ... (Dz.U. 2024 poz 935)"""
    out = []
    for x in (v or "").split("~"):
        f = [p.strip() for p in x.split("^")]
        if len(f) < 3:
            out.append(", ".join(p for p in f if p))
            continue
        main = ", ".join(p for p in f[1:3] if p)
        out.append(f"{main} ({f[0].replace(' nr 0 ', ' ')})" if f[0] and main else main or f[0])
    return "\n".join(p for p in out if p)


def build(rec, case):
    """orzeczenie + sprawa -> (kolumny, treść do pokazania, skrót)"""
    m, s, case = rec["m"], rec["s"], case or {}
    syg = case.get("sygnatura", "")
    if not syg:
        hit = SYGN.search(m.get("numer", ""))
        syg = hit.group(0) if hit else ""
    known = dict(SECTIONS)
    sections = [[lab, s[k]] for k, lab in SECTIONS if s.get(k)] + [[k, v] for k, v in s.items() if k not in known]
    wynik_txt = m.get("tresc_wyniku", "")
    konczace = {"t": "tak", "true": "tak", "1": "tak", "n": "nie", "false": "nie", "0": "nie"}
    kon = m.get("konczace", "")
    meta = [("Sędziowie", _lista(m.get("sedziowie"))), ("Posiedzenie", m.get("posiedzenie")),
            ("Kończy postępowanie", konczace.get(kon.lower(), kon)),
            ("Skarżony organ", case.get("rodzaj_organu")), ("Przedmiot", _lista(case.get("przedmioty"))),
            ("Symbole", _lista(case.get("symbole"))), ("Hasła", _lista(m.get("hasla"))), ("Powołane przepisy", _przepisy(m.get("przepisy"))),
            ("Sygnatury powiązane", _lista(case.get("sygn_powiazane"), ", ")), ("Data wpływu", case.get("data_wplywu")),
            ("Publikacje", m.get("publikacje")), ("Glosy", m.get("glosy"))]
    doc = dict(key=rec["id"], sprawa=m.get("sprawa", ""), sygnatura=syg, sygn_norm=norm_sygn(syg),
               data=iso(m.get("data_orzeczenia", "")), sad=case.get("sad") or m.get("sad", ""),
               rodzaj=_pick(RODZAJE, m.get("rodzaj_orzeczenia", "")) or m.get("rodzaj_orzeczenia", ""),
               wynik=_pick(WYNIKI, wynik_txt) or _pick(WYNIKI, s.get("sentencja", "")[-600:]),
               wynik_txt=wynik_txt[:300],
               zrodlo=f"https://orzeczenia.nsa.gov.pl/doc/{rec['id'].upper()}"
               if re.fullmatch(r"[0-9A-Fa-f]{10}", rec["id"]) else "")
    body = {"s": sections, "m": [[k, v] for k, v in meta if v]}
    h = hashlib.blake2b(json.dumps([doc, body], ensure_ascii=False).encode(), digest_size=12).digest()
    return doc, body, h
