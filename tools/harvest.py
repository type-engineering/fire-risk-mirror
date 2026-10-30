#!/usr/bin/env python3
"""Waldbrandgefahrenstufe ernten → `level.json` (Schema 1) + `level-source.txt`.

Die Nationalparkverwaltung Harz stuft die Waldbrandgefahr in Stufen 1…5 ein.
Die Seite zeigt diese Stufe in einer Kachel an. Ihr Wert kommt entweder
schon im HTML (`data-stufe`) oder wird clientseitig aus dem Kartendienst des
Herausgebers nachgeladen. Der Ernter nimmt dieselbe Reihenfolge wie die Seite:

1. `data-stufe` der Kachel, falls dort ein Wert steht.
2. sonst die Abfrage des Kartendienstes, die die Seite selbst abschickt.

Gespeichert wird genau eine Zahl. Alles, was keine Stufe 1…5 ist, ist ein
Fehler und kein Wert: Das Skript bricht ab und lässt den letzten guten Stand
stehen. "Keine Stufe" darf nie wie "alles in Ordnung" aussehen.

    tools/harvest.py --out level.json --source-out level-source.txt
    tools/harvest.py --fixture seite.html --feed-fixture feed.json …   # offline, für Tests
"""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

PAGE_URL = "https://www.nationalpark-harz.de/de/waldbrand/"

# Der Kartendienst, den die Seite selbst abfragt (Skriptblock am Seitenende).
FEED_URL = ("https://services-eu1.arcgis.com/QfhFJO45CK0rDeLL/ArcGIS/rest/services/"
            "waldbrandgefahrenstufen_aktuell/FeatureServer/0/query?f=json"
            "&where=melderegion%3D%27Nationalpark%20Harz%27&outFields=gefahrenst"
            "&returnGeometry=false")

USER_AGENT = ("fire-risk-mirror/1.0 (+https://github.com/type-engineering/fire-risk-mirror; "
              "taeglicher Spiegel, ein Abruf pro Tag)")

REGION = "Nationalpark Harz"

# Die Kachel der Seite, in die der Stufenwert geschrieben wird.
KACHEL_ID = "feuerkachel"

# Bezeichnungen laut Kodierung des Kartendienstes (`gefahrenst`).
LABELS = {
    1: "sehr geringe Gefahr",
    2: "geringe Gefahr",
    3: "mittlere Gefahr",
    4: "hohe Gefahr",
    5: "sehr hohe Gefahr",
}

# Wartezeiten zwischen Abruf-Versuchen. Kurz genug, dass der Lauf nicht
# festhängt, lang genug für einen Neustart auf der Gegenseite.
RETRY_WAITS = (3, 10, 30)

# Die Stufe ändert sich nicht stündlich. Zwei Tage Gültigkeit überbrücken einen
# ausgebliebenen Lauf, ohne einen alten Stand als aktuell auszugeben.
VALID_DAYS = 2


class HarvestError(RuntimeError):
    """Ernte fehlgeschlagen oder der Wert ist keine Stufe 1…5."""


class FetchError(HarvestError):
    """Abruf endgültig fehlgeschlagen (nach allen Versuchen)."""


def stufe(wert, quelle: str) -> int:
    """Eine Rohangabe → Stufe 1…5. Alles andere ist ein Fehler, kein Wert.

    `1.0`, `"3 "` oder `None` werden bewusst abgelehnt: lieber ein Abbruch
    als eine Zahl, die still umgedeutet wurde.
    """
    text = str(wert).strip() if wert is not None else ""
    if not re.fullmatch(r"[1-5]", text):
        raise HarvestError(f"{quelle}: {wert!r} ist keine Stufe 1…5")
    return int(text)


def feed_stufe(roh: bytes) -> int:
    """Antwort des Kartendienstes → Stufe 1…5.

    Der Dienst meldet Fehler als HTTP 200 mit `{"error": …}`; das muss als
    Fehler ankommen und nicht als "keine Zeile". Liefert er mehrere Zeilen für
    die Region, müssen alle dieselbe Stufe nennen — die Seite selbst nähme
    stillschweigend die erste, ein Spiegel darf bei einem Widerspruch nicht raten.
    """
    antwort = json.loads(roh)
    if not isinstance(antwort, dict):
        raise HarvestError("Kartendienst: Antwort ist kein Objekt")
    if "error" in antwort:
        fehler = antwort["error"]
        meldung = fehler.get("message") if isinstance(fehler, dict) else fehler
        raise HarvestError(f"Kartendienst meldet Fehler: {meldung}")
    features = antwort.get("features")
    if not isinstance(features, list) or not features:
        raise HarvestError("Kartendienst liefert keine Zeile für die Nationalparkregion")

    werte = set()
    for zeile in features:
        attribute = zeile.get("attributes") if isinstance(zeile, dict) else None
        if not isinstance(attribute, dict):
            raise HarvestError("Kartendienst: Zeile ohne attributes")
        werte.add(stufe(attribute.get("gefahrenst"), "gefahrenst"))
    if len(werte) != 1:
        raise HarvestError(f"Kartendienst widerspricht sich: Stufen {sorted(werte)}")
    return werte.pop()


def harvest(html: str, lade_feed) -> tuple[int, str, bytes | None]:
    """HTML → (Stufe, Quell-Extrakt, Antwort des Kartendienstes oder None).

    `lade_feed` ist ein Aufruf ohne Argumente, der den Kartendienst als Bytes
    liefert. Er wird nur aufgerufen, wenn die Kachel keinen Wert trägt. Dann
    kommt die Antwort als drittes Element zurück: Sie ist die Quelle der Stufe
    und ihr Hash gehört in den Datensatz, nicht der der Seite, die den Wert
    gar nicht enthält. `None` heißt: Die Stufe stand im HTML.

    Der Extrakt ist die eine Rohzeile, aus der die Stufe stammt, etwa
    `gefahrenst=1`. Er wird *vor* der Einordnung genommen, damit `verify.py`
    die Zahl gegen die Quelle prüfen kann und nicht gegen sich selbst.
    """
    soup = BeautifulSoup(html, "html.parser")
    kachel = soup.find(id=KACHEL_ID)
    if kachel is None:
        raise HarvestError(f"Kachel #{KACHEL_ID} fehlt — Layout der Quelle geändert?")

    im_html = (kachel.get("data-stufe") or "").strip()
    if im_html:
        wert = stufe(im_html, "data-stufe")
        return wert, f"data-stufe={wert}\n", None

    roh_feed = lade_feed()
    wert = feed_stufe(roh_feed)
    return wert, f"gefahrenst={wert}\n", roh_feed


def fetch(url: str) -> bytes:
    """Holt eine URL, mit Wiederholung bei vorübergehenden Fehlern.

    Wiederholt wird bei Verbindungsfehlern, 5xx und 429. Die übrigen 4xx werden
    nicht wiederholt: Hartnäckiges Nachfragen ist gegenüber einer fremden Seite
    unhöflich, und ein 404 wird beim dritten Versuch nicht zu einer Seite.
    """
    import requests  # nur im Abruf-Pfad nötig

    letzter = ""
    for versuch in range(len(RETRY_WAITS) + 1):
        if versuch:
            warte = RETRY_WAITS[versuch - 1]
            print(f"  Versuch {versuch + 1}/{len(RETRY_WAITS) + 1} in {warte}s ({letzter})",
                  file=sys.stderr)
            time.sleep(warte)
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        except requests.RequestException as exc:
            letzter = type(exc).__name__
            continue

        if resp.status_code == 429 or resp.status_code >= 500:
            letzter = f"HTTP {resp.status_code}"
            continue
        if resp.status_code >= 400:
            raise FetchError(f"HTTP {resp.status_code} — wird nicht wiederholt")
        return resp.content

    raise FetchError(f"nach {len(RETRY_WAITS) + 1} Versuchen aufgegeben ({letzter})")


def _lesen(pfad: str) -> bytes:
    with open(pfad, "rb") as f:
        return f.read()


def main() -> int:
    ap = argparse.ArgumentParser(description="Waldbrandgefahrenstufe ernten → Schema 1")
    ap.add_argument("--out", default="level.json", help="Zieldatei für die Nutzdaten.")
    ap.add_argument("--source-out", default="level-source.txt",
                    help="Zieldatei für den Quell-Extrakt.")
    ap.add_argument("--fixture", help="Lokale HTML-Datei statt Abruf (Tests).")
    ap.add_argument("--feed-fixture", help="Lokale JSON-Datei statt Kartendienst (Tests).")
    ap.add_argument("--valid-days", type=int, default=VALID_DAYS,
                    help=f"Gültigkeitsdauer ab generatedAt in Tagen (Vorgabe: {VALID_DAYS}).")
    ap.add_argument("--generated-at", default=None,
                    help="ISO-Zeitstempel überschreiben (Tests, reproduzierbare Läufe).")
    args = ap.parse_args()

    try:
        roh = _lesen(args.fixture) if args.fixture else fetch(PAGE_URL)
        lade_feed = ((lambda: _lesen(args.feed_fixture)) if args.feed_fixture
                     else (lambda: fetch(FEED_URL)))
        wert, extrakt, roh_feed = harvest(roh.decode("utf-8", errors="replace"), lade_feed)
    except FetchError as exc:
        print(f"FEHLER: Abruf fehlgeschlagen: {exc}. Lasse alten Stand stehen.",
              file=sys.stderr)
        return 4
    except (HarvestError, ValueError) as exc:
        print(f"FEHLER: {exc}. Lasse alten Stand stehen.", file=sys.stderr)
        return 2

    if args.generated_at:
        erzeugt = datetime.fromisoformat(args.generated_at)
    else:
        erzeugt = datetime.now(timezone.utc).replace(microsecond=0)

    feed = {
        "schemaVersion": 1,
        "generatedAt": erzeugt.isoformat(),
        "validUntil": (erzeugt + timedelta(days=args.valid_days)).isoformat(),
        "source": PAGE_URL,
        # Die Antwort, aus der die Stufe gelesen wurde — nicht zwingend die Seite.
        "dataUrl": PAGE_URL if roh_feed is None else FEED_URL,
        "sourceSha256": hashlib.sha256(roh if roh_feed is None else roh_feed).hexdigest(),
        "extractSha256": hashlib.sha256(extrakt.encode("utf-8")).hexdigest(),
        "region": REGION,
        "level": wert,
        "label": LABELS[wert],
    }

    with open(args.source_out, "w", encoding="utf-8") as f:
        f.write(extrakt)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"OK: Stufe {wert} ({LABELS[wert]}) · Quelle {extrakt.strip()} → {args.out}, "
          f"{args.source_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
