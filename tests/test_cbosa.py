from datetime import date, timedelta

import pytest
from conftest import case, doc, pack

from app import export, updater, web
from app.db import get_state
from app.text import fold, mark_regex, parse


def d(n):
    return (date.today() + timedelta(n)).isoformat()


def batch(a, b):
    return [case(i) for i in range(a, b)], [doc(i) for i in range(a, b)]


def count(c):
    return c.execute("SELECT count(*) FROM docs").fetchone()[0]


def find(q, **k):
    return web.search(**{**dict(q=q, sad="", rodzaj="", wynik="", od="", do="", sort="trafnosc", odmiana=1, strona=1), **k})


def test_aktualizacje(env):
    site, c = env

    def run(n):
        updater.run_once(c)
        assert count(c) == n

    pack(site / f"{d(-20)}_pełna_baza.tgz", *batch(0, 30))
    run(30)
    assert get_state(c)["uwaga"]                         # 20 dni ciszy: ostrzeżenie
    pack(site / f"{d(-13)}_przyrost.tgz", *batch(30, 40))
    run(40)
    assert not get_state(c)["uwaga"]
    pack(site / "przyrosty" / f"{d(-6)}.tgz", *batch(40, 55))
    run(55)
    pack(site / "przyrost.tgz", *batch(55, 60))
    run(60)
    pack(site / "przyrost.tgz", *batch(60, 90))          # podmieniony pod tą samą nazwą
    run(90)
    pack(site / f"{d(0)}_pełna_baza.tgz", *batch(0, 95))  # bez dziury pełna baza jest zbędna
    run(90)


def test_zmieniona_sprawa_odswieza_orzeczenie(env):
    site, c = env
    pack(site / f"{d(-7)}_pełna_baza.tgz", *batch(1, 5))
    updater.run_once(c)
    pack(site / f"{d(0)}_przyrost.tgz", [case(1, sygn_powiazane="III FSK 5/26")])
    updater.run_once(c)
    assert find("FSK 5/26")["ile"] == 1


def test_szukanie_i_zapis(env):
    site, c = env
    tekst = "Skarżąca wniosła opłatę.\n\nPodała błędny numer rejestracyjny, art. 77 § 1 k.p.a."
    pack(site / f"{d(0)}_pełna_baza.tgz", *batch(1, 5), [case(9, sygnatura="I GSK 9/24"), doc(9, tekst=tekst)])
    updater.run_once(c)
    for q in ("wnieśli LUB wniosła", '"numer rejestracyjny"', "I GSK 9/24", "i gsk 9/24", "podała -podatkowy", "nic LUB błędne"):
        assert [w["sygnatura"] for w in find(q)["wyniki"]] == ["I GSK 9/24"], q
    i = find("I GSK 9/24")["wyniki"][0]["id"]
    assert "## Uzasadnienie" in web.plik(i, "md").body.decode()
    assert web.plik(i, "pdf").body.startswith(b"%PDF")


def test_nieznany_uklad_zatrzymuje_import(env):
    site, c = env
    pack(site / f"{d(0)}_pełna_baza.tgz", [{"foo": 1, "bar": 2}])
    with pytest.raises(updater.Stop, match="foo"):
        updater.run_once(c)


@pytest.mark.parametrize("q", ['"', "NEAR(", "* ^ :", "-x", "§", "OR OR", 'a" OR 1'])
def test_dziwne_zapytania_nie_wywalaja_bazy(env, q):
    expr, _ = parse(q)
    if expr:
        env[1].execute("SELECT count(*) FROM fts WHERE fts MATCH ?", (expr,)).fetchone()


def test_podswietlenia_trzymaja_pozycje():
    s = "Wniósł OPŁATĘ za postój"
    m = mark_regex(parse("opłata")[1]).search(fold(s))
    assert s[m.start():m.end()] == "OPŁATĘ"


def test_nazwa_pliku():
    assert export.filename({"sygnatura": "I SA/Kr 1004/23", "data": "2023-12-15"}, "pdf") == "I_SA-Kr_1004-23_2023-12-15.pdf"
