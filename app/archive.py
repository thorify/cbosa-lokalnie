"""Strumieniowe czytanie paczki: nic nie ląduje rozpakowane na dysku."""
import gzip
import tarfile


def lines(path):
    """Kolejne linie JSON ze wszystkich plików w paczce."""
    with tarfile.open(path, "r|*") as t:
        for m in t:
            n = m.name.lower()
            if not m.isfile() or not n.endswith((".jsonl.gz", ".json.gz", ".jsonl", ".json")):
                continue
            b = t.extractfile(m).read()
            if b[:2] == b"\x1f\x8b":
                b = gzip.decompress(b)
            for x in b.split(b"\n"):
                if x.strip():
                    yield x
