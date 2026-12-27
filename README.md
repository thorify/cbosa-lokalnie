# cbosa-lokalnie

[![testy](../../actions/workflows/test.yml/badge.svg)](../../actions/workflows/test.yml)

Wszystkie opublikowane orzeczenia NSA i wojewódzkich sądów administracyjnych na własnym serwerze.
Baza sama się pobiera, sama się aktualizuje i przeszukuje się ją z przeglądarki, także w telefonie.
Bez chmury, konta i kluczy API.

*In English: a self-hosted search engine for the complete public database of Polish administrative court
rulings (CBOSA). It downloads the official bulk dump, keeps it up to date and runs on Docker Compose.*

| Jasny | Ciemny |
|---|---|
| ![Widok orzeczenia, motyw jasny](docs/jasny.png) | ![Widok orzeczenia, motyw ciemny](docs/ciemny.png) |

## Skąd to się wzięło

23 grudnia 2026 r. Naczelny Sąd Administracyjny
[udostępnił całą bazę CBOSA jako plik do pobrania](https://www.nsa.gov.pl/aktualnosci/ogloszenia/komunikat-w-sprawie-udostepnienia-centralnej-bazy-orzeczen-sadow-administracyjnych-w-formie-pliku-do-pobrania/).
Zapowiedział przyrosty co tydzień i odświeżoną pełną bazę co miesiąc. Archiwum ma ponad 9 GB,
a komunikat nie opisuje, jak jest zbudowane. Ten projekt zamienia je w wyszukiwarkę,
a [układ pliku jest opisany niżej](#jak-zbudowany-jest-plik-nsa).

## Co potrafi

- Szuka słów razem z odmianą, dokładnych fraz i sygnatur. Ogonki i wielkość liter nie mają znaczenia.
- Filtruje po sądzie, rodzaju orzeczenia, wyniku i latach.
- Podświetla trafienia i pozwala po nich skakać. Sygnatury w tekście są klikalne.
- Pokazuje inne orzeczenia w tej samej sprawie i sygnatury powiązane.
- Zapisuje orzeczenie do PDF albo Markdown.
- Wznawia urwane pobieranie, pilnuje miejsca na dysku i ostrzega, gdy długo nie ma nowej paczki.

## Instalacja od zera

### 1. Czego potrzebujesz

- Komputera z Linuksem, który może chodzić całą dobę: NAS, mini PC, stary laptop albo serwer.
- Około 50 GB wolnego miejsca, najlepiej na SSD. Gotowa baza zajmuje 28 GB, a na czas importu dochodzi archiwum, ponad 9 GB.
- 4 GB RAM.
- Dockera z wtyczką Compose. Jeśli go nie masz, zainstaluj według
  [oficjalnej instrukcji](https://docs.docker.com/engine/install/) i sprawdź:

```bash
docker compose version
```

### 2. Pobierz projekt

```bash
git clone https://github.com/thorify/cbosa-lokalnie.git
cd cbosa-lokalnie
cp .env.example .env
```

### 3. Przygotuj katalog na bazę

Sprawdź, na którym dysku masz miejsce (`df -h`), i załóż tam katalog, który należy do Ciebie:

```bash
sudo install -d -o "$(id -u)" -g "$(id -g)" /sciezka/do/cbosa
```

Wpisz go w `.env` jako `DATA_DIR`. Jeśli `id -u` pokazuje coś innego niż 1000, popraw też `PUID` i `PGID`.

### 4. Uruchom

```bash
docker compose up -d --build
```

Otwórz <http://127.0.0.1:8420>. Kropka w prawym górnym rogu pokazuje, co się dzieje:
pobieranie, czytanie spraw, import i ewentualne błędy.

Najpierw ściąga się ponad 9 GB, potem importują się orzeczenia. Na domowym NAS-ie z dyskiem NVMe trwało to
około 2 godzin, na wolniejszym sprzęcie licz więcej. Szukać można już w trakcie, w tym, co zdążyło wejść.

**Nie restartuj kontenera `updater` podczas importu.** Nic się nie zepsuje, ale zacznie plik od początku.

## Dostęp z innych urządzeń

Strona **nie ma logowania** i domyślnie widać ją tylko na serwerze. Masz trzy wyjścia:

**Tunel SSH**, najprościej, nic nie zmieniasz na serwerze:

```bash
ssh -N -L 8420:127.0.0.1:8420 uzytkownik@serwer
```

Potem wejdź na <http://localhost:8420>.

**Sieć domowa.** W `.env` ustaw `BIND` na adres serwera w sieci, np. `192.168.1.10`, i zrób `docker compose up -d web`.
Porty otwarte przez Dockera omijają reguły `ufw`, więc nie licz na to, że zapora je zasłoni.

**Domena i HTTPS.** Zostaw `BIND=127.0.0.1` i postaw przed stroną reverse proxy. Przykład dla Caddy
działającego na tym samym hoście, wpuszcza tylko sieć lokalną i Tailscale:

```caddyfile
orzeczenia.example.com {
    @obcy not remote_ip private_ranges 100.64.0.0/10
    respond @obcy 403
    reverse_proxy 127.0.0.1:8420
}
```

Nie wystawiaj strony do internetu bez logowania po drodze (np. Authentik, Authelia).
Zapytania mówią sporo o Twoich sprawach, a ciężkie potrafią zająć cały procesor.

## Jak szukać

| Wpisz | Znajdzie |
|---|---|
| `opłata dodatkowa parkowanie` | wszystkie słowa naraz, także odmienione |
| `"numer rejestracyjny"` | dokładnie taką frazę |
| `zarzut "art. 34 § 2"` | słowo i konkretny przepis |
| `parkowanie -"karta parkingowa"` | bez podanej frazy |
| `omyłka LUB pomyłka` | jedno albo drugie |
| `egzekuc*` | słowa z takim początkiem |
| `I GSK 1087/24` | orzeczenia w tej sprawie |

Odmiana działa przez obcięcie końcówki, a nie słownik. Czasem złapie za dużo, a słów,
w których zmienia się temat (`pomyłka`, `pomyłek`), nie połączy.

## Utrzymanie

| Co | Jak |
|---|---|
| Podgląd pracy | `docker compose logs -f updater` |
| Nowa wersja programu | `git pull && docker compose up -d --build` |
| Sama strona, bez ruszania importu | `docker compose build web && docker compose up -d --no-deps web` |
| Zajęte miejsce | `du -sh` na katalogu z `DATA_DIR` |
| Kopia zapasowa | niepotrzebna, baza odbuduje się z archiwum NSA |

Ustawienia są opisane w [`.env.example`](.env.example).

### Gdy coś nie działa

- **`Permission denied` albo `unable to open database file`:** katalog `DATA_DIR` nie należy do `PUID:PGID`.
- **`CERTIFICATE_VERIFY_FAILED`:** serwer NSA potrafi nie dosłać certyfikatu pośredniego. Program sam go dociąga
  i dalej w pełni sprawdza łańcuch. Jeśli błąd wraca, sprawdź, czy serwer ma dostęp do internetu po HTTP.
- **„NSA zmienił układ pliku”:** import zatrzymał się celowo. Zgłoś to w Issues razem z treścią komunikatu.
- **Zapytanie za szerokie:** po 25 sekundach jest przerywane. Dodaj słowo albo zawęź lata.

## Jak zbudowany jest plik NSA

Ustalone na paczce `2026-12-23_pełna_baza.tgz`. To nie jest oficjalna dokumentacja.

W archiwum `.tgz` są tysiące plików `data-NNNNNNNN.jsonl.gz`. W każdej linii jest jeden rekord JSON,
jednego z dwóch rodzajów, w przypadkowej kolejności.

**Sprawa:**

| Pole | Przykład |
|---|---|
| `sprawa` | `lu66324`, klucz łączący z orzeczeniami |
| `sygnatura` | `I SA/Lu 115/18` |
| `sad`, `data_wplywu` | nazwa sądu, `2018-02-02` |
| `symbole`, `przedmioty`, `rodzaj_organu` | opis sprawy, lista rozdzielona znakiem `~` |
| `sygn_powiazane` | `II FSK 2720/18` |

**Orzeczenie:**

| Pole | Co zawiera |
|---|---|
| `id` | identyfikator orzeczenia |
| `metadata.sprawa` | klucz sprawy. **Sygnatury szukaj w rekordzie sprawy** |
| `metadata.*` | m.in. `data_orzeczenia`, `rodzaj_orzeczenia`, `tresc_wyniku`, `posiedzenie`, `sedziowie`, `hasla`, `przepisy` |
| `sections.*` | `tezy`, `sentencja`, `uzasadnienie`, `odrebne` |

Listy są sklejone znakiem `~`, a pola wewnątrz `przepisy` znakiem `^`:
`Dz.U. 2024 nr 0 poz 935^art. 176 § 1 pkt 2^Ustawa z dnia...^2024-06-26^Z`.

## Jak to działa w środku

```
baza-orzeczenia.nsa.gov.pl ──> updater ──> SQLite + FTS5 ──> web ──> przeglądarka
                               co 6 godzin   jeden plik       FastAPI
```

- **`updater`** czyta archiwum strumieniowo, bez rozpakowywania na dysk. Robi dwa przebiegi: najpierw sprawy, potem orzeczenia.
- **`web`** otwiera bazę tylko do odczytu. Strona to zwykły HTML, CSS i JavaScript, bez zewnętrznych skryptów i fontów.
- Oba kontenery działają bez roota, z systemem plików tylko do odczytu i bez dodatkowych uprawnień.

Testy, na podrobionej stronie NSA:

```bash
pip install -r requirements.txt pytest && pytest
```

## Zanim zaczniesz na tym polegać

- Projekt jest **nieoficjalny** i nie ma związku z NSA.
- Według NSA baza ma charakter informacyjny i nie jest zbiorem urzędowym. Ważne cytaty sprawdzaj w
  [CBOSA](https://orzeczenia.nsa.gov.pl).
- Orzeczenia są zanonimizowane przez sądy, ale anonimizacja bywa zawodna. Nie próbuj ustalać tożsamości stron.
- Jeśli NSA usunie orzeczenie z bazy, w Twojej kopii ono zostanie. Żeby zacząć od czysta, zatrzymaj kontenery,
  usuń `cbosa.db*` z katalogu danych i uruchom je ponownie.
- To wyszukiwarka, a nie porada prawna.

## Licencja

Kod: [MIT](LICENSE). Font Source Serif 4: [SIL OFL 1.1](app/font/LICENSE).
Orzeczenia nie są częścią repozytorium. Każdy pobiera je sam z NSA, na
[warunkach ponownego wykorzystywania](https://www.nsa.gov.pl) podanych w BIP NSA.
