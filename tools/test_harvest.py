#!/usr/bin/env python3
"""Deterministischer Test: synthetische Fixtures → erwartete Stufe.

Ohne pytest, wie die übrigen Skripte hier: `python3 tools/test_harvest.py`,
Exit 0 = grün.

Dieser Test ist das Gate vor dem Netzabruf. Er verhindert, dass ein
beschädigter Ernter überhaupt die Gelegenheit bekommt, die veröffentlichte
Stufe zu überschreiben — insbesondere den Fall, in dem er still etwas anderes
als eine Stufe 1…5 liefert.

Die Fixtures sind erfunden (siehe ihren Kopf). Ein Abzug der echten Seite wäre
deren Mitveröffentlichung.

Der letzte Block fährt die Kette so, wie der Workflow sie fährt: ernten →
signieren → prüfen, jeweils über die Kommandozeile, mit einem Wegwerfschlüssel.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from harvest import HarvestError, feed_stufe, harvest  # noqa: E402
import envelope as env  # noqa: E402
from verify import check_extract  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")


def lesen(name: str) -> str:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


def feed(name: str):
    return lambda: lesen(name).encode("utf-8")


def nie_aufrufen():
    raise AssertionError("Kartendienst darf bei gesetztem data-stufe nicht abgefragt werden")


def bricht_ab(aufruf) -> bool:
    try:
        aufruf()
    except (HarvestError, ValueError):
        return True
    return False


def lauf(*argumente: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *argumente], capture_output=True, text=True)


def main() -> int:
    fehler = []

    def pruefe(bedingung: bool, beschreibung: str):
        print(("✓ " if bedingung else "✗ ") + beschreibung)
        if not bedingung:
            fehler.append(beschreibung)

    # Stufe aus dem Kartendienst, wenn die Kachel leer ist. Die Antwort kommt
    # zurück: ihr Hash gehört in den Datensatz.
    stufe, extrakt, roh = harvest(lesen("synthetisch.html"), feed("feed-synthetisch.json"))
    pruefe(stufe == 3 and extrakt == "gefahrenst=3\n" and roh == lesen("feed-synthetisch.json").encode(),
           "leere Kachel → Stufe 3 aus dem Kartendienst, Antwort wird mitgeliefert")

    # Stufe aus dem HTML, wenn die Kachel sie trägt — der Dienst wird dann nicht gefragt.
    stufe, extrakt, roh = harvest(lesen("synthetisch-gesetzt.html"), nie_aufrufen)
    pruefe(stufe == 4 and extrakt == "data-stufe=4\n" and roh is None,
           "Kachel mit data-stufe=4 → Stufe 4, kein Abruf des Kartendienstes")

    # Fail-closed: alles, was keine Stufe 1…5 ist, bricht ab.
    pruefe(bricht_ab(lambda: harvest(lesen("synthetisch.html"), feed("feed-ungueltig.json"))),
           "Kartendienst liefert 9 → Abbruch")
    pruefe(bricht_ab(lambda: harvest(lesen("synthetisch.html"), feed("feed-leer.json"))),
           "Kartendienst ohne Zeile → Abbruch")
    pruefe(bricht_ab(lambda: harvest(lesen("synthetisch.html"), feed("feed-fehler.json"))),
           "Kartendienst meldet {\"error\": …} bei HTTP 200 → Abbruch")
    pruefe(bricht_ab(lambda: harvest("<html><body><p>Wartungsarbeiten</p></body></html>",
                                     nie_aufrufen)),
           "fehlende Kachel (Layoutwechsel) → Abbruch")
    pruefe(bricht_ab(lambda: harvest(
               lesen("synthetisch-gesetzt.html").replace('data-stufe="4"', 'data-stufe="4.0"'),
               nie_aufrufen)),
           "data-stufe=\"4.0\" wird nicht still zu 4 umgedeutet")

    # Formen, die der Dienst nicht haben sollte, die aber nie als Traceback enden dürfen.
    for roh_antwort, beschreibung in [
        (b"[]", "Antwort ist eine Liste"),
        (b'{"features": [1]}', "Zeile ist keine Struktur"),
        (b'{"features": [{"attributes": null}]}', "attributes ist null"),
        (b'{"features": [{"attributes": {"gefahrenst": null}}]}', "gefahrenst ist null"),
        (b"keine json", "Antwort ist kein JSON"),
    ]:
        pruefe(bricht_ab(lambda r=roh_antwort: feed_stufe(r)), f"Kartendienst: {beschreibung} → Abbruch")

    zwei_gleiche = b'{"features":[{"attributes":{"gefahrenst":2}},{"attributes":{"gefahrenst":2}}]}'
    zwei_verschiedene = b'{"features":[{"attributes":{"gefahrenst":2}},{"attributes":{"gefahrenst":3}}]}'
    pruefe(feed_stufe(zwei_gleiche) == 2, "mehrere Zeilen mit gleicher Stufe → Stufe")
    pruefe(bricht_ab(lambda: feed_stufe(zwei_verschiedene)),
           "mehrere Zeilen mit verschiedenen Stufen → Abbruch statt Raten")

    # Deckung zwischen Stufe und Extrakt.
    feed_beispiel = {"level": 4}
    pruefe(check_extract(feed_beispiel, "data-stufe=4\n") == [],
           "Deckung: Extrakt mit gleicher Stufe ist gedeckt")
    pruefe(check_extract(feed_beispiel, "gefahrenst=2\n") != [],
           "Deckung: Extrakt mit anderer Stufe wird beanstandet")
    pruefe(check_extract(feed_beispiel, "gefahrenst=4\ngefahrenst=4\n") != [],
           "Deckung: mehrere Stufenzeilen werden beanstandet")

    # Schema: Stufe und Bezeichnung müssen zusammenpassen.
    import jsonschema
    from harvest import LABELS, PAGE_URL, REGION
    with open(os.path.join(HERE, "level.schema.json"), encoding="utf-8") as f:
        pruefer = jsonschema.Draft202012Validator(json.load(f))

    def gueltig(level, label) -> bool:
        return pruefer.is_valid({
            "schemaVersion": 1, "generatedAt": "2026-10-30T05:00:00+00:00",
            "validUntil": "2026-11-01T05:00:00+00:00", "source": PAGE_URL, "dataUrl": PAGE_URL,
            "sourceSha256": "0" * 64, "extractSha256": "0" * 64, "region": REGION,
            "level": level, "label": label})

    pruefe(all(gueltig(n, text) for n, text in LABELS.items()),
           "Schema: alle fünf Stufen mit ihrer Bezeichnung sind gültig")
    pruefe(not gueltig(1, LABELS[5]) and not gueltig(5, LABELS[1]),
           "Schema: Stufe und Bezeichnung passen nicht zusammen → ungültig")
    pruefe(not gueltig(0, LABELS[1]) and not gueltig(6, LABELS[5]),
           "Schema: Stufe 0 und 6 sind ungültig")

    # Die ganze Kette über die Kommandozeile, wie im Workflow.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    with tempfile.TemporaryDirectory() as tmp:
        def pfad(name):
            return os.path.join(tmp, name)

        schluessel = Ed25519PrivateKey.generate()
        with open(pfad("k1.pem"), "wb") as f:
            f.write(schluessel.private_bytes(serialization.Encoding.PEM,
                                             serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
        with open(pfad("KEYS"), "w") as f:
            f.write(f"k1 {env.public_raw(schluessel).hex()}\n")

        ernte = lauf(os.path.join(HERE, "harvest.py"),
                     "--fixture", os.path.join(FIXTURES, "synthetisch.html"),
                     "--feed-fixture", os.path.join(FIXTURES, "feed-synthetisch.json"),
                     "--out", pfad("level.json"), "--source-out", pfad("level-source.txt"))
        pruefe(ernte.returncode == 0, "Kette: harvest.py über die Kommandozeile → Exit 0")

        signiert = lauf(os.path.join(HERE, "sign.py"), "--payload", pfad("level.json"),
                        "--out", pfad("level.signed.json"), "--key-id", "k1",
                        "--key-file", pfad("k1.pem"))
        pruefe(signiert.returncode == 0, "Kette: sign.py → Exit 0")

        def verifiziere(*extra):
            return lauf(os.path.join(HERE, "verify.py"), "--envelope", pfad("level.signed.json"),
                        "--keys", pfad("KEYS"), "--expect-json", pfad("level.json"), *extra)

        gruen = verifiziere("--source", pfad("level-source.txt"))
        pruefe(gruen.returncode == 0 and "Alle Stufen bestanden" in gruen.stdout,
               "Kette: verify.py → alle Stufen bestanden (inkl. Schema und Deckung)")

        with open(pfad("level.json"), encoding="utf-8") as f:
            daten = json.load(f)
        pruefe(daten["level"] == 3 and daten["label"] == "mittlere Gefahr"
               and daten["dataUrl"].startswith("https://services-eu1.arcgis.com/"),
               "Kette: Datensatz trägt Stufe, Bezeichnung und Datenquelle des Kartendienstes")

        with open(pfad("fremd.txt"), "w") as f:
            f.write("gefahrenst=5\n")
        rot = verifiziere("--source", pfad("fremd.txt"))
        pruefe(rot.returncode == 1, "Kette: untergeschobener Extrakt → verify.py scheitert")

        with open(pfad("level.json"), "ab") as f:
            f.write(b" ")
        rot = verifiziere()
        pruefe(rot.returncode == 1, "Kette: veränderte level.json → verify.py scheitert")

        kaputt = lauf(os.path.join(HERE, "harvest.py"),
                      "--fixture", os.path.join(FIXTURES, "synthetisch.html"),
                      "--feed-fixture", os.path.join(FIXTURES, "feed-ungueltig.json"),
                      "--out", pfad("neu.json"), "--source-out", pfad("neu.txt"))
        pruefe(kaputt.returncode == 2 and not os.path.exists(pfad("neu.json")),
               "Kette: ungültige Stufe → Exit 2, es wird nichts geschrieben")

    if fehler:
        print(f"\n{len(fehler)} Test(s) rot.")
        return 1
    print("\nAlle Tests grün.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
