import functools
import gzip
import http.server
import io
import json
import sys
import tarfile
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))


def case(i, **k):
    return {"sprawa": f"lu{i}", "sygnatura": f"I SA/Lu {i}/18", "sad": "Wojewódzki Sąd Administracyjny w Lublinie",
            "data_wplywu": "2018-02-02", "symbole": "6112 Podatek", "przedmioty": "opłaty",
            "rodzaj_organu": "Dyrektor Izby", "sygn_powiazane": "", **k}


def doc(i, sprawa=None, tekst="Uzasadnienie testowe.", **k):
    return {"id": f"{i:010X}", "metadata": {
        "sprawa": sprawa or f"lu{i}", "sad": "Wojewódzki Sąd Administracyjny w Lublinie", "data_orzeczenia": "2018-05-06",
        "rodzaj_orzeczenia": "Wyrok", "tresc_wyniku": "Oddalono skargę", "paragraph_separator": "\n\n", **k},
        "sections": {"tezy": "", "sentencja": "Oddala skargę.", "uzasadnienie": tekst, "odrebne": ""}}


def pack(path, *groups):
    path.parent.mkdir(exist_ok=True)
    with tarfile.open(path, "w:gz") as t:
        for n, g in enumerate(groups):
            b = gzip.compress("\n".join(json.dumps(r, ensure_ascii=False) for r in g).encode())
            ti = tarfile.TarInfo(f"./x/data-{n:08}.jsonl.gz")
            ti.size = len(b)
            t.addfile(ti, io.BytesIO(b))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Podrobiona strona NSA i pusta baza."""
    from app import db, updater, web
    site, data = tmp_path / "site", tmp_path / "data"
    site.mkdir()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(updater, "BASE", f"http://127.0.0.1:{srv.server_port}/")
    for m in (db, updater, web):
        monkeypatch.setattr(m, "DATA", data)
    for m in (db, web):
        monkeypatch.setattr(m, "DB", data / "cbosa.db")
    monkeypatch.setattr(updater, "INBOX", data / "pobrane")
    web._local.__dict__.clear()
    c = db.connect(write=True)
    yield site, c
    c.close()
    srv.shutdown()
