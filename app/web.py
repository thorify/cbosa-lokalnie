import re
import sqlite3
import threading
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import export
from .db import DATA, DB, connect, get_case, get_state, unpack
from .records import build
from .text import SYGN, SYGN_Q, fold, mark_regex, norm_sygn, parse

STATIC = Path(__file__).parent / "static"
CAP = 10000
PAGE = 20
app = FastAPI(title="CBOSA lokalnie", docs_url=None, redoc_url=None, openapi_url=None)
_local = threading.local()


@app.middleware("http")
async def headers(req, call_next):
    r = await call_next(req)
    r.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if not req.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.exception_handler(sqlite3.OperationalError)
async def sql_error(_, e):
    if "interrupted" in str(e):
        return JSONResponse({"detail": "To zapytanie jest za szerokie. Dodaj słowo albo zawęź datę."}, 503)
    return JSONResponse({"detail": f"Błąd bazy: {e}"}, 500)


def db():
    if not DB.exists():
        raise HTTPException(503, "Baza jeszcze nie powstała.")
    if not getattr(_local, "c", None):
        _local.c = connect()
    return _local.c


def limited(c, seconds=25):
    t = threading.Timer(seconds, c.interrupt)
    t.daemon = True
    t.start()
    return t


def snippets(body, rx, n=2, width=130):
    out = []
    if rx:
        for lab, txt in body["s"] + body["m"]:
            last = -1
            for m in rx.finditer(fold(txt)):
                if m.start() < last:
                    continue
                a, b = max(0, m.start() - width), min(len(txt), m.end() + width)
                if a:
                    a = txt.find(" ", a, m.start()) + 1 or a
                if b < len(txt):
                    sp = txt.rfind(" ", m.end(), b)
                    b = sp if sp > 0 else b
                frag = txt[a:b]
                hits = [[x.start(), x.end()] for x in rx.finditer(fold(frag))]
                out.append(dict(gdzie=lab, t=frag, h=hits, pre=a > 0, post=b < len(txt)))
                last = b
                if len(out) >= n:
                    return out
    if not out and body["s"]:
        t = body["s"][-1][1] if len(body["s"]) == 1 else body["s"][0][1]
        out.append(dict(gdzie="", t=t[:260], h=[], pre=False, post=len(t) > 260))
    return out


def body(c, r):
    return build(unpack(r["z"]), get_case(c, r["sprawa"]))[1]


@app.get("/api/szukaj")
def search(q: str = Query("", max_length=500), sad: str = "", rodzaj: str = "", wynik: str = "",
           od: str = "", do: str = "", sort: str = "trafnosc", odmiana: int = 1, strona: int = Query(1, ge=1, le=500)):
    c = db()
    q = q.strip()
    where, args = [], []
    # sama sygnatura -> prosto do sprawy
    is_syg = bool(SYGN_Q.fullmatch(q))
    expr, marks = (None, []) if is_syg else parse(q, bool(odmiana))
    if q and not is_syg and not expr:
        raise HTTPException(400, "Wpisz choć jedno słowo do znalezienia, samo wykluczenie nie wystarczy.")
    if is_syg:
        where.append("d.sygn_norm = ?")
        args.append(norm_sygn(q))
    if sad == "WSA":
        where.append("d.sad LIKE 'Wojew%'")
    elif sad:
        where.append("d.sad = ?")
        args.append(sad)
    for col, v in (("rodzaj", rodzaj), ("wynik", wynik)):
        if v:
            where.append(f"d.{col} = ?")
            args.append(v)
    for op, v in ((">=", od), ("<=", do)):
        if v:
            if not re.fullmatch(r"\d{4}(-\d{2}-\d{2})?", v):
                raise HTTPException(400, "Zła data.")
            where.append(f"d.data {op} ?")
            args.append(v if len(v) > 4 else v + ("-01-01" if op == ">=" else "-12-31"))
    order = {"najnowsze": "d.data DESC, d.id DESC", "najstarsze": "d.data, d.id"}.get(sort)
    if expr:
        src = "fts JOIN docs d ON d.id = fts.rowid"
        where.insert(0, "fts MATCH ?")
        args.insert(0, expr)
        order = order or "bm25(fts, 3.0, 1.0)"
    else:
        src, order = "docs d", order or "d.data DESC, d.id DESC"
    cond = " WHERE " + " AND ".join(where) if where else ""
    t = limited(c)
    try:
        csrc, ccond = ("fts", " WHERE fts MATCH ?") if expr and len(where) == 1 else (src, cond)
        n = c.execute(f"SELECT count(*) FROM (SELECT 1 FROM {csrc}{ccond} LIMIT {CAP + 1})", args).fetchone()[0]
        ids = [r[0] for r in c.execute(f"SELECT d.id FROM {src}{cond} ORDER BY {order} LIMIT ? OFFSET ?",
                                       (*args, PAGE, (strona - 1) * PAGE))]
    finally:
        t.cancel()
    rx = mark_regex(marks)
    out = []
    for i in ids:
        r = c.execute("SELECT d.*, t.z FROM docs d JOIN texts t USING(id) WHERE d.id=?", (i,)).fetchone()
        out.append(dict(id=i, sygnatura=r["sygnatura"], data=r["data"], sad=r["sad"], rodzaj=r["rodzaj"],
                        wynik=r["wynik"], wynik_txt=r["wynik_txt"], frag=snippets(body(c, r), rx)))
    return dict(ile=min(n, CAP), wiecej=n > CAP, strona=strona, stron=min(500, -(-min(n, CAP) // PAGE)), wyniki=out)


@app.get("/api/orzeczenie/{i}")
def doc(i: int, q: str = Query("", max_length=500), odmiana: int = 1):
    c = db()
    r = c.execute("SELECT d.*, t.z FROM docs d JOIN texts t USING(id) WHERE d.id=?", (i,)).fetchone()
    if not r:
        raise HTTPException(404, "Nie ma takiego orzeczenia.")
    b = body(c, r)
    inne = [dict(x) for x in c.execute("SELECT id, data, rodzaj, wynik FROM docs WHERE sprawa=? AND id<>? AND sprawa<>'' "
                                      "ORDER BY data LIMIT 50", (r["sprawa"], i))]
    rx = mark_regex(parse(q, bool(odmiana))[1])
    sec = []
    for lab, txt in b["s"]:
        sygn = [[m.start(), m.end()] for m in SYGN.finditer(txt)]
        sec.append(dict(l=lab, t=txt, h=[[m.start(), m.end()] for m in rx.finditer(fold(txt))] if rx else [], s=sygn))
    return dict(id=i, **{k: r[k] for k in ("sygnatura", "data", "sad", "rodzaj", "wynik", "wynik_txt", "zrodlo")},
                sekcje=sec, inne=inne,
                meta=[[k, v, [[m.start(), m.end()] for m in SYGN.finditer(v)] if k == "Sygnatury powiązane" else []] for k, v in b["m"]])


@app.get("/api/plik/{i}.{fmt}")
def plik(i: int, fmt: str):
    c = db()
    r = c.execute("SELECT d.*, t.z FROM docs d JOIN texts t USING(id) WHERE d.id=?", (i,)).fetchone()
    if not r or fmt not in ("pdf", "md"):
        raise HTTPException(404, "Nie ma takiego pliku.")
    d, b, _ = build(unpack(r["z"]), get_case(c, r["sprawa"]))
    data, typ = ((export.pdf(d, b), "application/pdf") if fmt == "pdf"
                 else (export.markdown(d, b).encode(), "text/markdown; charset=utf-8"))
    return Response(data, media_type=typ, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(export.filename(d, fmt))}"})


@app.get("/api/stan")
def stan():
    if not DB.exists():
        return dict(stan=None, praca=dict(co="start"))
    c = db()
    s = get_state(c)
    s["pliki"] = [dict(r) for r in c.execute("SELECT * FROM files ORDER BY kiedy DESC LIMIT 12")]
    return s


@app.post("/api/sprawdz")
def check():
    (DATA / "sprawdz-teraz").touch()
    return dict(ok=True)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
