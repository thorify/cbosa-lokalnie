"""Gdy serwer nie dosyła certyfikatu pośredniego, dociągamy go tak jak przeglądarka
(adres jest w certyfikacie serwera). Weryfikacja zostaje pełna: łańcuch i tak musi
skończyć się na zaufanym urzędzie."""
import ssl
import tempfile

import certifi
import httpx


def _info(pem):
    with tempfile.NamedTemporaryFile("w", suffix=".pem") as f:
        f.write(pem)
        f.flush()
        return ssl._ssl._test_decode_cert(f.name)


def context(host, port=443, cafile=None):
    ctx = ssl.create_default_context(cafile=cafile or certifi.where())
    # bez tego dociągnięty certyfikat sam stałby się zaufany
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    pem = ssl.get_server_certificate((host, port), timeout=30)
    for _ in range(4):
        url = next((u for u in _info(pem).get("caIssuers", ()) if u.startswith("http://")), None)
        if not url:
            break
        raw = httpx.get(url, timeout=30, follow_redirects=True).raise_for_status().content
        pem = raw.decode() if raw.lstrip().startswith(b"-----BEGIN") else ssl.DER_cert_to_PEM_cert(raw)
        d = _info(pem)
        if d["subject"] == d["issuer"]:      # korzenia nigdy nie bierzemy z sieci
            break
        ctx.load_verify_locations(cadata=pem)
        print("dociągnięty certyfikat pośredni:", url, flush=True)
    return ctx
