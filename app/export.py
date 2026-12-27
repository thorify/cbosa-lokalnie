"""Zapis pojedynczego orzeczenia do PDF i Markdown."""
import re
from pathlib import Path

from fpdf import FPDF

FONT = Path(__file__).parent / "font"
NOTA = "Kopia z bazy CBOSA (NSA). Baza ma charakter informacyjny i nie jest zbiorem urzędowym."


def day(s):
    return ".".join(reversed(s.split("-"))) if s else ""


def filename(d, ext):
    name = re.sub(r"\s+", "_", d["sygnatura"].replace("/", "-")) or f"orzeczenie_{d['key']}"
    return re.sub(r"[^\w.-]", "", f"{name}_{d['data']}".strip("_")) + "." + ext


def head(d):
    return ", ".join(x for x in (d["rodzaj"], d["sad"], day(d["data"])) if x)


def markdown(d, body):
    out = [f"# {d['sygnatura'] or 'Bez sygnatury'}", head(d)]
    if d["wynik_txt"]:
        out.append(f"**Wynik:** {d['wynik_txt']}")
    meta = [f"- **{k}:** " + "; ".join(v.split("\n")) for k, v in body["m"]]
    if d["zrodlo"]:
        meta.append(f"- **Źródło:** {d['zrodlo']}")
    out.append("\n".join(meta))
    for lab, txt in body["s"]:
        out += [f"## {lab}", *txt.split("\n")]
    return "\n\n".join(x for x in out + ["---", NOTA] if x) + "\n"


class Pdf(FPDF):
    syg = ""

    def footer(self):
        self.set_y(-15)
        self.set_font("s", size=8.5)
        self.set_text_color(110)
        self.cell(0, 5, self.syg)
        self.set_x(self.l_margin)
        self.cell(0, 5, f"{self.page_no()} / {{nb}}", align="R")
        self.set_text_color(25)


def pdf(d, body):
    p = Pdf()
    p.syg = d["sygnatura"]
    p.add_font("s", "", FONT / "Regular.ttf")
    p.add_font("s", "B", FONT / "SemiBold.ttf")
    p.set_title(f"{d['sygnatura']}, {head(d)}")
    p.set_lang("pl")
    p.set_margins(25, 22, 25)
    p.set_auto_page_break(True, 24)
    p.add_page()
    p.set_text_color(25)

    def par(txt, size=11, h=5.8, style="", after=2.4, align="L"):
        p.set_font("s", style, size)
        p.multi_cell(0, h, txt, align=align, new_x="LMARGIN", new_y="NEXT")
        p.ln(after)

    def title(txt):
        if p.will_page_break(24):            # nagłówek nie zostaje sam na dole strony
            p.add_page()
        p.ln(4)
        p.start_section(txt)
        par(txt, 13.5, 7, "B", 2)

    par(d["sygnatura"] or "Bez sygnatury", 20, 9, "B", 1)
    par(head(d), 11, 5.8, after=1.5)
    if d["wynik_txt"]:
        par(d["wynik_txt"], 11, 5.8, "B", 3)
    for k, v in body["m"]:
        p.set_font("s", "B", 9.5)
        y = p.get_y()
        p.multi_cell(38, 4.9, k, align="L", new_x="RIGHT", new_y="TOP")
        p.set_xy(p.l_margin + 41, p.get_y() if p.get_y() < y else y)
        p.set_font("s", "", 9.5)
        p.multi_cell(0, 4.9, v, align="L", new_x="LMARGIN", new_y="NEXT")
        p.ln(1.2)
    for lab, txt in body["s"]:
        title(lab)
        for x in txt.split("\n"):
            par(x)
    p.ln(3)
    p.set_text_color(110)
    par(NOTA, 8.5, 4.4, after=0)
    if d["zrodlo"]:
        p.set_font("s", "", 8.5)
        p.cell(0, 4.6, d["zrodlo"], link=d["zrodlo"])
    return bytes(p.output())
