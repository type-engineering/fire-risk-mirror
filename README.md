# fire-risk-mirror

Ein täglich gespiegelter, **signierter** Datensatz: die aktuelle
Waldbrandgefahrenstufe (1–5) für den Nationalpark Harz, eingestuft von der
Nationalparkverwaltung und hier als eine einzige Zahl pro Tag geteilt.

Wie beim [def-mirror](https://github.com/type-engineering/def-mirror) ist der
Zweck die **Nachvollziehbarkeit**: Jeder ausgelieferte Stand liegt als datierter
Commit vor, zusammen mit der Signatur und dem Rohwert, aus dem er entstanden ist.

## Artefakte

| Datei | Inhalt |
|---|---|
| `level.json` | Nutzdaten: die Stufe |
| `level.signed.json` | dieselben Bytes in einem signierten Umschlag |
| `level-source.txt` | Quell-Extrakt: die Rohzeile, aus der die Stufe stammt |
| `KEYS` | öffentliche Schlüssel (Vertrauensanker) |
| `tools/` | Ernter, Prüfwerkzeug, Schema, Tests, Auslöser (`tools/trigger/`) |
| `SECURITY.md` | Meldeweg und bekannte Grenzen |

## Prüfen

```bash
python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/verify.py --envelope level.signed.json --keys KEYS \
    --expect-json level.json --source level-source.txt
```

Geprüft wird in den folgenden Stufen:

1. **Umschlag**: Form, Verfahren und Version wie erwartet.
2. **Signatur**: gültig unter dem Schlüssel zur genannten `keyId`.
3. **Schema**: Nutzdaten entsprechen `tools/level.schema.json`.
4. **Frische**: `validUntil` noch nicht verstrichen?
5. **Byte-Gleichheit**: `level.json` ist Byte für Byte das, was signiert wurde.
6. **Herkunft**: `extractSha256` passt zum Quell-Extrakt.
7. **Deckung**: der Extrakt enthält genau eine Stufenzeile, und ihr Wert ist die veröffentlichte Stufe.

Exit 0 heißt: alle Stufen bestanden.

## Schema — `level.json`

Maschinenlesbar: `tools/level.schema.json` (JSON Schema 2020-12).

```json
{
  "schemaVersion": 1,
  "generatedAt": "2026-10-30T05:13:00+00:00",
  "validUntil": "2026-11-01T05:13:00+00:00",
  "source": "https://www.nationalpark-harz.de/de/waldbrand/",
  "dataUrl": "https://services-eu1.arcgis.com/…/FeatureServer/0/query?…",
  "sourceSha256": "<SHA-256 der Antwort unter dataUrl>",
  "extractSha256": "<SHA-256 von level-source.txt>",
  "region": "Nationalpark Harz",
  "level": 1,
  "label": "sehr geringe Gefahr"
}
```

| Feld | Bedeutung |
|---|---|
| `schemaVersion` | `1`. Ein neues Pflichtfeld oder ein geänderter Typ verlangt eine neue Version. |
| `generatedAt` | Zeitpunkt des Laufs. Clients sollten einen Stand ablehnen, der nicht neuer ist als ihr vorhandener. |
| `source` | Seite der Nationalparkverwaltung, zu der die Stufe gehört. |
| `dataUrl` | Die Antwort, aus der die Stufe tatsächlich gelesen wurde: der Kartendienst, den die Seite abfragt (oder die Seite selbst, falls sie den Wert schon im HTML trägt). |
| `sourceSha256` | SHA-256 genau dieser Antwort. Wer `dataUrl` abruft, kann vergleichen; die Antwort selbst wird nicht mitveröffentlicht. Der Vergleich gelingt nur zeitnah: Die Antwort des Kartendienstes war über Minuten byte-gleich, hat sich aber über Nacht verändert, ohne dass sich die Stufe änderte. Dauerhaft belastbar ist deshalb `level-source.txt`, nicht dieser Hash. |
| `validUntil` | Ab hier gilt die Stufe als **unbekannt**, nicht als „in Ordnung". Gültigkeit: zwei Tage. |
| `level` | Ganzzahl 1…5 |
| `label` | Bezeichnung zur Stufe, siehe unten. Das Schema erzwingt die Paarung; `level: 1` mit `label: "sehr hohe Gefahr"` ist ungültig. |

| Stufe | Bezeichnung |
|---|---|
| 1 | sehr geringe Gefahr |
| 2 | geringe Gefahr |
| 3 | mittlere Gefahr |
| 4 | hohe Gefahr |
| 5 | sehr hohe Gefahr |

## Quelle und Methode

Die Seite zeigt die Stufe in einer Kachel (`#feuerkachel`). Der Ernter geht in
derselben Reihenfolge vor wie die Seite selbst:

1. Steht im HTML ein Wert in `data-stufe`, wird er übernommen.
2. Sonst wird der Kartendienst abgefragt, den die Seite für die Kachel nutzt
   (Melderegion „Nationalpark Harz", Feld `gefahrenst`).

Jeder andere Wert als 1…5, eine fehlende Kachel oder eine leere Antwort des
Dienstes bricht den Lauf ab. Der letzte gute Stand bleibt dann im Repo stehen.
Eine Stufe „null" gibt es nicht, und ein Abbruch soll nie wie „keine Gefahr"
aussehen.

Die Seite und, falls nötig, der Kartendienst werden **einmal täglich** abgerufen. Wiederholt wird nur bei
vorübergehenden Fehlern (Verbindung, 5xx, 429), nicht bei 4xx.

## Einrichtung (einmalig)

Die privaten Schlüssel entstehen von Hand und offline. Sie gehören in kein
Repository. Dieses Feed hat **eigene** Schlüssel, die des def-mirror werden
nicht wiederverwendet: Jeder Feed hat seinen eigenen Vertrauensanker.

```bash
# 1. Auf dem eigenen Rechner, nicht im Repo. Aktiv (k1) und Reserve (k2):
openssl genpkey -algorithm ed25519 -out ~/keys/fire-risk-k1.pem
openssl genpkey -algorithm ed25519 -out ~/keys/fire-risk-k2.pem

# 2. Öffentliche Teile ausgeben und in KEYS eintragen (Zeilen "k1 <64 Hex>", "k2 <64 Hex>"):
.venv/bin/python tools/pubkey.py --key ~/keys/fire-risk-k1.pem --key-id k1
.venv/bin/python tools/pubkey.py --key ~/keys/fire-risk-k2.pem --key-id k2

# 3. Den Inhalt von fire-risk-k1.pem als Repository-Secret SIGNING_KEY_PEM hinterlegen
#    (Settings → Secrets and variables → Actions). k2 kommt in keine CI.
#    Optional: HEALTHCHECK_PING_URL für den Totmannschalter.

# 4. Beide Schlüssel sichern (Seed auf Papier, mit Rückspiel-Probe):
.venv/bin/python tools/keybackup.py export --key ~/keys/fire-risk-k1.pem --key-id k1

# 5. KEYS committen, dann einmal von Hand: Actions → validate → Run workflow
#    (prüft Runner und Quelle, veröffentlicht nichts), danach mirror → Run workflow.
```

Ohne eingetragenen Schlüssel veröffentlicht der Lauf **nichts**. Das ist Absicht.

Den Fingerabdruck aus Schritt 2 notieren und mit dem Ausgabe-Fingerabdruck des
Signierens vergleichen. Ein Abweichen ist ein Alarm, kein Versehen.

Die Auslöser, die den Lauf pünktlich anstoßen (cron-job.org, Cloudflare Worker,
healthchecks.io), stehen in `tools/trigger/README.md`.

## Umschlagformat — `level.signed.json`

Maschinenlesbar: `tools/envelope.schema.json`.

```json
{
  "envelopeVersion": 1,
  "alg": "ed25519",
  "keyId": "k1",
  "keyEpoch": 1,
  "payload": "<Base64 der exakten Bytes von level.json>",
  "sig": "<Base64 der Ed25519-Signatur>"
}
```

Signiert werden die **rohen Bytes** der Nutzdaten, nicht deren Base64-Darstellung:

```
base64decode(payload) == bytes(level.json)
ed25519_verify(pubkey[keyId], sig, jene Bytes)
```

## Schlüssel, Epochen, Widerruf

Ed25519, ein aktiver Schlüssel (`k1`, Epoche 1) und eine Reserve (`k2`,
Epoche 2). Kein CA, kein Widerrufsserver, keine Ablaufdaten. Die privaten
Schlüssel entstehen von Hand und offline; `k1` liegt zusätzlich als Secret bei
GitHub Actions, `k2` in keiner CI.

> **Clients merken sich die höchste Epoche, die sie je gültig gesehen haben, und
> weisen danach jede niedrigere ab — auch bei gültiger Signatur.**

Dieser Feed hat eigene Schlüssel und teilt keine mit anderen Spiegeln.

## Was die Signatur leistet — und was nicht

| Prüfung | Beantwortet | Deckt **nicht** ab |
|---|---|---|
| TLS | „Kommt die Datei von diesem Host?" | ob der Inhalt dort vom Herausgeber stammt |
| Ed25519 | „Hat die Pipeline des Herausgebers diese Bytes erzeugt?" | ob die Zahl inhaltlich stimmt |
| Quell-Extrakt + Deckung | „Passt die veröffentlichte Stufe zur Rohzeile?" | ob die Quelle recht hat |

Die Pipeline, die die Stufe erzeugt, signiert sie auch. Wer sie übernimmt,
signiert mit. Dagegen wirkt die öffentliche Historie: eine Fälschung müsste
dauerhaft stehen bleiben und wäre für jeden sichtbar, der mitliest. Weiteres in
`SECURITY.md`.

## Lizenz

**Code und Schemata unter MIT** (`LICENSE`). **Für die Daten gilt `DATA.md`**:
Die Stufe stammt von der Nationalparkverwaltung Harz. Sie ist keine amtliche
Veröffentlichung dieses Repositorys.

## Rhythmus und Ausfallverhalten

Ein Lauf pro Tag. Läuft der Abruf ins Leere oder liefert der Parser keine
gültige Stufe, bricht die Pipeline ab und **lässt den letzten guten Stand
stehen**, statt einen erfundenen oder leeren zu veröffentlichen.

Fehlt der Signaturschlüssel, veröffentlicht die Pipeline **nichts**.
