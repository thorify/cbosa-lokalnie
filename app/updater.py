"""Pilnuje strony NSA: pobiera pełną bazę, potem dokłada przyrosty."""
import json
import os
import re
import shutil
import sys
import time
import traceback
from contextlib import closing
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from . import archive, tls
from .db import DATA, connect, get_case, get_state, pack, set_state, unpack
from .records import build, is_case, is_doc, slim_case, slim_doc
from .text import fold

BASE = os.environ.get("BASE_URL", "https://baza-orzeczenia.nsa.gov.pl/")
HOURS = float(os.environ.get("CHECK_HOURS", "6"))
QUIET = int(os.environ.get("QUIET_DAYS", "14"))
KEEP = os.environ.get("KEEP_ARCHIVES", "0") == "1"
EXT = (".tgz", ".tar.gz", ".tar", ".json.gz", ".jsonl.gz")
INBOX = DATA / "pobrane"
MIN_FREE = int(float(os.environ.get("MIN_FREE_GB", "5")) * 1e9)


class Stop(Exception):
    """Błąd, który człowiek ma zobaczyć na stronie."""


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.out += [v for k, v in attrs if k == "href" and v]


def listing(cl):
    """Paczki ze strony głównej i z podkatalogów o jeden poziom niżej."""
    res, dirs, root = {}, [BASE], None
    for i, page in enumerate(dirs):              # lista rośnie tylko przy stronie głównej
        r = cl.get(page)
        if i and r.status_code >= 400:
            continue
        r.raise_for_status()
        root = root or str(r.url).split("?")[0]
        p = Links()
        p.feed(r.text)
        for h in p.out:
            u = urljoin(str(r.url), h)
            path = unquote(urlsplit(u).path)
            if not u.startswith(root) or urlsplit(u).query:
                continue
            if path.endswith("/"):
                if not i and u != root and u not in dirs and len(dirs) < 40:
                    dirs.append(u)
                continue
            name = Path(path).name
            if not name.lower().endswith(EXT):
                continue
            m = re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", name)
            res[name] = dict(name=name, url=u, data="-".join(m.groups()) if m else "",
                             pelna="peln" in fold(name) or "full" in fold(name))
    if not res:
        raise Stop("Na stronie NSA nie ma żadnej paczki do pobrania. Możliwe, że zmienili układ strony.")
    return list(res.values())


def replaced(cl, files, c):
    """Przyrosty podmienione pod tą samą nazwą (poznajemy po rozmiarze) wracają do kolejki."""
    size = {r["name"]: r["size"] for r in c.execute("SELECT name, size FROM files WHERE status='gotowe' AND NOT pelna")}
    for f in files:
        if size.get(f["name"]):
            r = cl.head(f["url"])
            now_size = int(r.headers.get("content-length", 0)) if r.status_code == 200 else 0
            if now_size and now_size != size[f["name"]]:
                c.execute("UPDATE files SET status='podmieniony' WHERE name=?", (f["name"],))


def stale(c):
    """NSA obiecał przyrost co tydzień, więc dłuższa cisza to sygnał, że coś nie gra."""
    last = c.execute("SELECT max(max(coalesce(nullif(data,''),''), CASE WHEN data='' THEN substr(kiedy,1,10) ELSE '' END)) "
                     "FROM files WHERE status IN ('gotowe','pominięte')").fetchone()[0]
    if last and (date.today() - date.fromisoformat(last)).days > QUIET:
        return (f"Ostatnia paczka jest z {'.'.join(reversed(last.split('-')))}, a NSA zapowiadał nową co tydzień. "
                "Zajrzyj na baza-orzeczenia.nsa.gov.pl, czy czegoś nie zmienili.")
    return None


def plan(files, c):
    """Co i w jakiej kolejności importować."""
    done = {r["name"]: r for r in c.execute("SELECT * FROM files WHERE status IN ('gotowe','pominięte')")}
    full = sorted((f for f in files if f["pelna"]), key=lambda f: f["data"])
    inc = sorted((f for f in files if not f["pelna"]), key=lambda f: (f["data"], f["name"]))
    last_full = max((r["data"] or "" for r in done.values() if r["pelna"] and r["status"] == "gotowe"), default=None)
    todo, skip = [], []
    if last_full is None:
        if not full:
            raise Stop("Na stronie NSA nie ma pełnej bazy, są tylko przyrosty.")
        todo.append(full[-1])
        last_full = full[-1]["data"]
    else:
        fresh = [f for f in full if f["name"] not in done and f["data"] > last_full]
        if fresh:
            f = fresh[-1]
            have = max([r["data"] or "" for r in done.values()]
                       + [i["data"] for i in inc if i["data"] <= f["data"]])
            # co tydzień jest przyrost: bez dziury nowa pełna baza nic nie wnosi
            gap = not have or (date.fromisoformat(f["data"]) - date.fromisoformat(have)).days > 8
            (todo if gap else skip).append(f)
            if gap:
                last_full = f["data"]
    todo += [f for f in inc if f["name"] not in done and (not f["data"] or f["data"] >= last_full)]
    return todo, skip


def download(cl, f, c):
    INBOX.mkdir(exist_ok=True)
    dst, part = INBOX / f["name"], INBOX / (f["name"] + ".part")
    for attempt in range(8):
        pos = part.stat().st_size if part.exists() else 0
        try:
            with cl.stream("GET", f["url"], headers={"Range": f"bytes={pos}-"} if pos else {}) as r:
                if r.status_code == 416:
                    part.unlink()
                    continue
                r.raise_for_status()
                if r.status_code != 206:
                    pos = 0
                total = pos + int(r.headers.get("content-length", 0))
                f["size"] = total
                if dst.exists():
                    if dst.stat().st_size == total:
                        return dst
                    dst.unlink()
                if shutil.disk_usage(DATA).free < total - pos + MIN_FREE:
                    raise Stop(f"Za mało miejsca na dysku, żeby pobrać {f['name']} ({total / 1e9:.1f} GB).")
                t = 0
                with open(part, "ab" if pos else "wb") as out:
                    for chunk in r.iter_bytes(1 << 20):
                        out.write(chunk)
                        pos += len(chunk)
                        if time.monotonic() - t > 2:
                            t = time.monotonic()
                            set_state(c, praca=dict(co="pobieranie", plik=f["name"], ile=pos, z=total))
            if total and part.stat().st_size != total:
                raise httpx.ReadError("urwane pobieranie")
            part.rename(dst)
            return dst
        except httpx.TransportError as e:
            print("pobieranie:", e, flush=True)
            time.sleep(min(300, 5 * 2 ** attempt))
    raise Stop(f"Nie udało się pobrać {f['name']}, spróbuję później.")


def store(c, rec, doc, body, h):
    old = c.execute("SELECT id, hash FROM docs WHERE key=?", (doc["key"],)).fetchone()
    if old and old["hash"] == h:
        return False
    cols = list(doc)
    if old:
        i = old["id"]
        c.execute(f"UPDATE docs SET hash=?, {', '.join(k + '=?' for k in cols)} WHERE id=?",
                  (h, *doc.values(), i))
        c.execute("DELETE FROM fts WHERE rowid=?", (i,))
    else:
        i = c.execute(f"INSERT INTO docs(hash, {', '.join(cols)}) VALUES(?{', ?' * len(cols)})",
                      (h, *doc.values())).lastrowid
    c.execute("INSERT OR REPLACE INTO texts VALUES(?,?)", (i, pack(rec)))
    head = "\n".join([doc["sygnatura"], doc["sad"], doc["rodzaj"], doc["wynik_txt"]] + [t for _, t in body["m"]])
    c.execute("INSERT INTO fts(rowid, head, body) VALUES(?,?,?)",
              (i, fold(head), fold("\n".join(t for _, t in body["s"]))))
    return True


class Batch:
    """Zatwierdza co tysiąc rekordów i pilnuje miejsca na dysku."""
    def __init__(self, c):
        self.c, self.n = c, 0

    def __enter__(self):
        self.c.execute("BEGIN")
        return self

    def tick(self, **praca):
        self.n += 1
        if self.n % 1000 == 0:
            set_state(self.c, praca=praca)
            self.c.execute("COMMIT")
            if shutil.disk_usage(DATA).free < MIN_FREE:
                raise Stop("Kończy się miejsce na dysku, przerwałem import. Po zwolnieniu miejsca dokończę sam.")
            self.c.execute("BEGIN")

    def __exit__(self, typ, *_):
        if self.c.in_transaction:
            self.c.execute("ROLLBACK" if typ else "COMMIT")


def load_cases(c, path, name):
    """Pierwszy przebieg: same sprawy. Orzeczenia tylko liczymy, żeby znać postęp."""
    docs = cases = 0
    other = None
    with Batch(c) as b:
        for x in archive.lines(path):
            if b'"sections"' in x:
                docs += 1
                continue
            r = json.loads(x)
            if not is_case(r):
                other = other or sorted(r)
                continue
            cases += 1
            j = json.dumps(slim_case(r), ensure_ascii=False)
            old = c.execute("SELECT j FROM sprawy WHERE sprawa=?", (r["sprawa"],)).fetchone()
            if not old or old["j"] != j:
                c.execute("INSERT OR REPLACE INTO sprawy VALUES(?,?)", (r["sprawa"], j))
                if c.execute("SELECT 1 FROM docs WHERE sprawa=? LIMIT 1", (r["sprawa"],)).fetchone():
                    c.execute("INSERT OR IGNORE INTO odswiez VALUES(?)", (r["sprawa"],))
            b.tick(co="sprawy", plik=name, ile=cases)
    if not docs and (other or not cases):
        raise Stop("W paczce nie ma orzeczeń w znanym układzie. Pola, które tam są: " + ", ".join(other or ["żadne"]))
    return docs


def check_sample(got):
    """Lepiej stanąć niż zaimportować milion rekordów bez sygnatur."""
    n = len(got)
    bad = [lab for lab, ok, part in (
        ("sygnatura", sum(bool(d["sygnatura"]) for d, _ in got), .7),
        ("data", sum(bool(d["data"]) for d, _ in got), .9),
        ("treść", sum(bool(b["s"]) for _, b in got), .5)) if ok < part * n]
    if bad:
        raise Stop("NSA zmienił układ pliku, w orzeczeniach brakuje: " + ", ".join(bad) + ".")


def do_import(c, path, name):
    total = load_cases(c, path, name)
    n = new = bad = 0
    sample = []
    start = time.monotonic()
    set_state(c, praca=dict(co="import", plik=name, ile=0, z=total))
    with Batch(c) as b:
        for x in archive.lines(path):
            if b'"sections"' not in x:
                continue
            n += 1
            try:
                r = json.loads(x)
                if not is_doc(r):
                    raise ValueError(f"nieznany rekord: {sorted(r)[:12]}")
                rec = slim_doc(r)
                d = build(rec, get_case(c, rec["m"].get("sprawa", "")))
            except (ValueError, TypeError, AttributeError, KeyError) as e:
                bad += 1
                if bad <= 20:
                    print("pominięty rekord:", repr(e), flush=True)
                if n >= 500 and bad > n / 2:
                    raise Stop("Większości orzeczeń nie umiem odczytać. NSA pewnie zmienił układ pliku.")
                continue
            new += store(c, rec, *d)
            if n <= 500:
                sample.append(d[:2])
                if n == 500:
                    check_sample(sample)
            b.tick(co="import", plik=name, ile=n, z=total, tempo=round(n / (time.monotonic() - start)))
        # sprawa mogła się zmienić (np. doszła sygnatura powiązana), a orzeczenie nie
        for (sp,) in c.execute("SELECT sprawa FROM odswiez").fetchall():
            case = get_case(c, sp)
            for (z,) in c.execute("SELECT z FROM texts JOIN docs USING(id) WHERE sprawa=?", (sp,)).fetchall():
                rec = unpack(z)
                new += store(c, rec, *build(rec, case))
        c.execute("DELETE FROM odswiez")
    return n, new, bad


def refresh_stats(c):
    r = c.execute("SELECT count(*) n, min(nullif(data,'')) od, max(data) do FROM docs").fetchone()
    courts = [dict(sad=x[0], n=x[1]) for x in
              c.execute("SELECT sad, count(*) FROM docs WHERE sad<>'' GROUP BY sad ORDER BY 2 DESC LIMIT 60")]
    set_state(c, stan=dict(n=r["n"], od=r["od"], do=r["do"]), sady=courts)
    c.execute("PRAGMA optimize")


def mark(c, f, status, n=0, new=0):
    c.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?)",
              (f["name"], f.get("size"), f["data"], int(f["pelna"]), status, n, new, now()))


def client():
    opt = dict(timeout=60, follow_redirects=True, headers={"User-Agent": "cbosa-lokalnie/1.0"})
    cl = httpx.Client(**opt)
    try:
        cl.head(BASE)
        return cl
    except httpx.ConnectError as e:
        cl.close()
        if "CERTIFICATE_VERIFY_FAILED" not in str(e):
            raise
    u = urlsplit(BASE)
    return httpx.Client(verify=tls.context(u.hostname, u.port or 443), **opt)


def run_once(c):
    set_state(c, praca=dict(co="sprawdzanie"), blad=None)
    with closing(client()) as cl:
        files = listing(cl)
        replaced(cl, files, c)
        todo, skip = plan(files, c)
        for f in skip:
            mark(c, f, "pominięte")
        for f in todo:
            path = download(cl, f, c)
            set_state(c, praca=dict(co="import", plik=f["name"], ile=0))
            n, new, bad = do_import(c, path, f["name"])
            mark(c, f, "gotowe", n, new)
            refresh_stats(c)
            print(f"{f['name']}: {n} orzeczeń, {new} nowych lub zmienionych, {bad} pominiętych", flush=True)
            if not KEEP:
                path.unlink(missing_ok=True)
    set_state(c, sprawdzono=now(), uwaga=stale(c))


def main():
    once = "--raz" in sys.argv
    c = connect(write=True)
    ask = DATA / "sprawdz-teraz"
    while True:
        ask.unlink(missing_ok=True)
        wait = HOURS * 3600
        try:
            run_once(c)
        except Exception as e:
            traceback.print_exc()
            msg = str(e) if isinstance(e, Stop) else f"{type(e).__name__}: {e}"
            set_state(c, blad=dict(tekst=msg, kiedy=now()))
            wait = min(wait, 1800)
        set_state(c, praca=None, nastepne=(datetime.now().astimezone() + timedelta(seconds=wait)).isoformat(timespec="seconds"))
        if once:
            return bool(get_state(c).get("blad"))
        end = time.time() + wait
        while time.time() < end and not ask.exists():
            time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
