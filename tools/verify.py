#!/usr/bin/env python3
"""Prüfwerkzeug für die veröffentlichte Waldbrandgefahrenstufe — für jeden, nicht nur für den Herausgeber.

Eine Signatur, die nur der Herausgeber prüfen kann, ist Dekoration. Dieses
Skript hängt nur an `cryptography` (plus optional `jsonschema`) und hat keinen
Bezug zu einer App: Wer wissen will, ob die Stufe auf seinem Gerät die
veröffentlichte ist, lädt sie und prüft selbst.

    python3 verify.py --url https://<host>/level.signed.json --keys KEYS
    python3 verify.py --envelope level.signed.json --key k1=<64 Hex>
    python3 verify.py --envelope level.signed.json --keys KEYS \
                      --expect-json level.json --source level-source.txt

Geprüft wird in Stufen, jede für sich aussagekräftig:

  1. Umschlag wohlgeformt, `alg`/`envelopeVersion` wie erwartet.
  2. Signatur gültig unter dem Schlüssel zur genannten `keyId`. Unbekannte
     keyId = Fehler. Genau so wirkt ein Widerruf.
  3. Nutzdaten gültig nach `level.schema.json`.
  4. `validUntil` noch nicht verstrichen (nur Hinweis, kein Fehlschlag — ein
     alter Stand ist nicht gefälscht, nur alt).
  5. Optional: Nutzdaten Byte für Byte identisch mit der lesbar
     veröffentlichten `level.json`.
  6. Optional: `extractSha256` passt zum veröffentlichten Quell-Extrakt.
  7. Optional: **Deckung** — der Extrakt enthält genau eine Stufenzeile, und
     ihr Wert ist die veröffentlichte Stufe.

Exit 0 = alles grün. Exit 1 = mindestens eine Prüfung gescheitert.
"""

import argparse
import binascii
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import envelope as env  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = os.path.join(HERE, "level.schema.json")

# Eine Zeile des Extrakts: `data-stufe=N` oder `gefahrenst=N`, mit N = 1…5.
EXTRAKT_ZEILE = re.compile(r"^(data-stufe|gefahrenst)=([1-5])$")


def _load_key_spec(spec: str):
    """`k1=<64 Hex>` oder `k1=pfad/zur/datei.pem|.raw` → (keyId, PublicKey)."""
    if "=" not in spec:
        raise SystemExit(f"--key erwartet keyId=WERT, bekam {spec!r}")
    key_id, value = spec.split("=", 1)
    if os.path.exists(value):
        with open(value, "rb") as f:
            return key_id, env.load_public_key(f.read())
    try:
        return key_id, env.load_public_key(binascii.unhexlify(value))
    except (binascii.Error, ValueError) as exc:
        raise SystemExit(f"--key {key_id}: weder Datei noch 64 Hex-Zeichen") from exc


def _load_keys_file(path: str) -> dict:
    """KEYS-Datei: je Zeile `<keyId> <64 Hex>`, `#` ist Kommentar.

    Das ist der veröffentlichte Vertrauensanker. Er liegt im öffentlichen Repo,
    und seine Einführung steht datiert in der Commit-Historie — ein nachträglich
    untergeschobener Schlüssel müsste diese Historie umschreiben.
    """
    keys = {}
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise SystemExit(f"{path}:{lineno}: erwartet `<keyId> <64 Hex>`")
            key_id, hexval = parts
            try:
                keys[key_id] = env.load_public_key(binascii.unhexlify(hexval))
            except (binascii.Error, ValueError) as exc:
                raise SystemExit(f"{path}:{lineno}: kein gültiger Schlüssel") from exc
    if not keys:
        raise SystemExit(f"{path}: keine Schlüssel gefunden")
    return keys


def _fetch(url: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "fire-risk-mirror-verify/1"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 — vom Nutzer genannte URL
        return resp.read()


def check_extract(feed: dict, extrakt: str) -> list[str]:
    """Deckung zwischen Stufe und Quell-Extrakt. Leere Liste heißt: gedeckt.

    Der Extrakt darf genau eine Stufenzeile enthalten, und deren Wert muss die
    veröffentlichte Stufe sein. Fehlt die Zeile, oder steht dort eine andere
    Zahl, hat der Spiegel etwas behauptet, das die Quelle so nicht sagt.
    """
    zeilen = [z.strip() for z in extrakt.splitlines() if z.strip()]
    treffer = [m for m in (EXTRAKT_ZEILE.match(z) for z in zeilen) if m]
    if len(zeilen) != 1 or len(treffer) != 1:
        return [f"Extrakt hat {len(zeilen)} Zeile(n), erwartet genau eine Stufenzeile"]
    quelle_wert = int(treffer[0].group(2))
    if quelle_wert != feed.get("level"):
        return [f"Extrakt zeigt Stufe {quelle_wert}, veröffentlicht ist {feed.get('level')}"]
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description="Signierte Waldbrandgefahrenstufe prüfen")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--envelope", help="Lokale level.signed.json.")
    src.add_argument("--url", help="URL der level.signed.json.")
    ap.add_argument("--key", action="append", default=[],
                    help="keyId=<64 Hex> oder keyId=<Datei>. Mehrfach möglich.")
    ap.add_argument("--keys", help="KEYS-Datei mit `<keyId> <64 Hex>` je Zeile.")
    ap.add_argument("--expect-json", help="Lesbare level.json für den Byte-Vergleich.")
    ap.add_argument("--source", help="Quell-Extrakt (level-source.txt) für Stufe 6 und 7.")
    ap.add_argument("--min-epoch", type=int, default=0,
                    help="Höchste bereits gesehene keyEpoch; niedrigere gelten als widerrufen.")
    args = ap.parse_args()

    keys = _load_keys_file(args.keys) if args.keys else {}
    for spec in args.key:
        key_id, key = _load_key_spec(spec)
        keys[key_id] = key
    if not keys:
        raise SystemExit("Kein öffentlicher Schlüssel angegeben (--keys oder --key).")

    raw = _fetch(args.url) if args.url else open(args.envelope, "rb").read()
    wrapped = json.loads(raw)

    fehler = []

    # 1 + 2 — Umschlag und Signatur.
    try:
        payload = env.unwrap(wrapped, keys, min_epoch=args.min_epoch)
        print(f"✓ Signatur gültig · keyId={wrapped.get('keyId')} · "
              f"Epoche {wrapped.get('keyEpoch')} · {len(payload)} Bytes Nutzdaten")
    except env.SigningError as exc:
        print(f"✗ Signatur: {exc}")
        return 1  # ohne gültige Signatur ist jede weitere Aussage wertlos

    feed = json.loads(payload)

    # 3 — Schema.
    try:
        import jsonschema
        jsonschema.Draft202012Validator(json.load(open(SCHEMA, encoding="utf-8"))).validate(feed)
        print("✓ Nutzdaten entsprechen level.schema.json")
    except ImportError:
        print("· jsonschema nicht installiert — Schemaprüfung übersprungen")
    except Exception as exc:  # noqa: BLE001 — Validierungsfehler jeder Ausprägung
        fehler.append(f"Schema: {exc}")
        print(f"✗ Schema: {str(exc).splitlines()[0]}")

    # 4 — Frische. Ein abgelaufener Stand ist nicht gefälscht, nur alt.
    try:
        gueltig_bis = datetime.fromisoformat(feed["validUntil"])
        rest = gueltig_bis - datetime.now(timezone.utc)
        if rest.total_seconds() < 0:
            print(f"· abgelaufen seit {-rest.days} Tagen (validUntil {feed['validUntil']})")
        else:
            print(f"✓ gültig noch {rest.days} Tage (bis {feed['validUntil']})")
    except (KeyError, ValueError) as exc:
        fehler.append(f"validUntil: {exc}")
        print(f"✗ validUntil unlesbar: {exc}")

    # 5 — Byte-Gleichheit mit der lesbaren Veröffentlichung.
    if args.expect_json:
        lesbar = open(args.expect_json, "rb").read()
        if lesbar == payload:
            print("✓ level.json Byte für Byte identisch mit den signierten Nutzdaten")
        else:
            fehler.append("level.json weicht von den signierten Nutzdaten ab")
            print("✗ level.json weicht von den signierten Nutzdaten ab")

    # 6 + 7 — Herkunft und Deckung.
    if args.source:
        extrakt = open(args.source, encoding="utf-8").read()
        if hashlib.sha256(extrakt.encode("utf-8")).hexdigest() == feed.get("extractSha256"):
            print("✓ extractSha256 passt zum Quell-Extrakt")
        else:
            fehler.append("extractSha256 passt nicht zum Quell-Extrakt")
            print("✗ extractSha256 passt nicht zum Quell-Extrakt")

        befunde = check_extract(feed, extrakt)
        if befunde:
            fehler.extend(befunde)
            for b in befunde:
                print(f"✗ Deckung: {b}")
        else:
            print(f"✓ Quell-Extrakt deckt die Stufe {feed['level']} ({extrakt.strip()})")

    if fehler:
        print(f"\n{len(fehler)} Prüfung(en) gescheitert.")
        return 1
    print("\nAlle Stufen bestanden.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
