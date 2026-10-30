# Sicherheitshinweise und Schwachstellenmeldung

Dieses Repository veröffentlicht einen signierten Datensatz. Wenn du einen
Fehler in der Signaturkette, im Prüfwerkzeug oder in den veröffentlichten Daten
findest, ist eine Meldung willkommen.

## Melden

**E-Mail:** `type.engineering@posteo.de` — gern mit dem Betreff
`[fire-risk-mirror] <kurze Beschreibung>`.

Hilfreich ist, was den Befund nachvollziehbar macht: betroffene Datei,
beobachtetes Verhalten, erwartetes Verhalten, und wenn möglich die Schritte
oder der Commit, an dem es auftritt.

Bitte **keine** öffentlichen Issues für Befunde, die sich ausnutzen lassen,
bevor sie behoben sind. Für alles andere — unklare Dokumentation, ein Feld, das
nicht zum Schema passt, ein Prüfwerkzeug, das nicht läuft — ist ein Issue genau
richtig.

## Meldungen

| Schritt | Ziel |
|---|---|
| Eingangsbestätigung | 7 Tage |
| Erste Einschätzung (betrifft es die Auslieferung?) | 14 Tage |
| Behebung oder ein begründeter Plan | 90 Tage |
| Öffentliche Darstellung nach Behebung | im Commit, auf Wunsch mit Namensnennung |

Meldungen, die die **Integrität der Auslieferung** betreffen — Signaturprüfung,
Schlüsselbehandlung, Möglichkeiten, einem Client eine falsche oder alte Stufe
unterzuschieben — werden vorgezogen.

## Geltungsbereich

**Im Geltungsbereich:**

- Die veröffentlichten Artefakte (`level.json`, `level.signed.json`,
  `level-source.txt`) und ihre Übereinstimmung untereinander.
- `tools/verify.py` und `tools/envelope.py`, einschließlich Fällen, in denen ein
  manipuliertes Dokument fälschlich als gültig durchgeht.
- Das Schema und die Frage, ob ein schemakonformes Dokument einen Client in
  einen unerwünschten Zustand bringen kann.
- Die in `KEYS` veröffentlichten Schlüssel und ihre Fingerabdrücke.

**Außerhalb:**

- Die Quelle, deren Stufe hier gespiegelt wird. Eine falsche oder veraltete
  Stufe *bei der Nationalparkverwaltung* gehört zu ihrem Betreiber.
- Die Infrastruktur des Hosters.
- Befunde, die allein aus einer automatischen Prüfung stammen, ohne dass ein
  konkreter Angriffsweg beschrieben ist.

## Wichtiger Hinweis zur Verwendung

Dieser Datensatz ist **kein Warnsystem**. Er kann veraltet sein (siehe
`validUntil`), die Quelle kann sich irren, und der Lauf kann ausfallen. Wer
Entscheidungen im Wald daran knüpft, hält sich an die Ausschilderung und die
Auskunft der Nationalparkverwaltung. Bei Rauch oder Feuer: Notruf 112.

## Bekannte, bewusst getragene Grenzen

Diese Punkte sind **keine** Schwachstellen, sondern dokumentierte
Entwurfsentscheidungen. Eine Meldung dazu ist trotzdem nicht falsch — aber sie
wird auf diesen Abschnitt verweisen:

1. **Die erzeugende Pipeline signiert selbst.** Wer sie übernimmt, signiert
   mit. Dagegen wirken die öffentliche Commit-Historie, der beiliegende
   Quell-Extrakt und die Prüfungen auf der Client-Seite — nicht die
   Signatur.
2. **Kein Widerrufsserver.** Der Widerruf läuft über die aufsteigende
   `keyEpoch`. Ein Gerät, dessen Netzverkehr dauerhaft kontrolliert wird,
   erfährt davon nichts; dagegen hilft nur ein Client-Update. Siehe README,
   Abschnitt „Schlüssel, Epochen, Widerruf".
3. **Die Signatur beglaubigt die Quelle nicht.** Sie sagt, dass die Pipeline
   diese Zahl erzeugt hat. Ob sie stimmt, zeigt der Quell-Extrakt gegen die
   Quelle.
4. **Der Kartendienst ist die eigentliche Quelle.** Die Seite der
   Nationalparkverwaltung lädt die Stufe aus einem Kartendienst nach; der
   Ernter liest dort. Ändert die Verwaltung diesen Weg, bricht der Lauf ab und
   lässt den letzten Stand stehen, statt zu raten.
5. **Zugriffsmetadaten.** Ein Abruf übergibt dem Hoster IP-Adresse und
   Zeitpunkt. Das ist bei jeder HTTPS-Auslieferung so und nicht abschaltbar.

## Selbst prüfen

Bevor du meldest, lohnt ein Prüflauf — er beantwortet die meisten Fragen von
selbst:

```bash
python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/verify.py --envelope level.signed.json --keys KEYS \
    --expect-json level.json --source level-source.txt
```

Schlägt eine Stufe fehl, obwohl die Artefakte frisch aus diesem Repository
stammen, ist das genau der Fall, den wir hören wollen.
