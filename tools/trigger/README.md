# Auslöser für den Tageslauf

GitHubs `schedule` startet regelmäßig 4–5 Stunden zu spät.
Pünktlich ist nur `workflow_dispatch` — also wird der Lauf von
außen angestoßen, und zwar von zwei voneinander unabhängigen Stellen. Die
Tagessperre in `mirror.yml` stellt sicher, dass nur ein Stand pro Tag
erfasst wird.

| Auslöser | Zeit (UTC) | Rolle |
|---|---|---|
| cron-job.org | 05:11 | extern, Hauptauslöser |
| Cloudflare Worker (`worker.js`) | 05:19 | extern, unabhängige Redundanz |
| GitHub `schedule` | 05:27, 06:57, 09:27 | Netz darunter, meist verspätet |
| healthchecks.io | Frist 06:04 | Alarm, wenn bis dahin kein Stand vorliegt |

Alle Schritte unten sind außerhalb des Repos einzurichten. Ohne sie läuft der
Workflow nur nach dem unzuverlässigen GitHub-`schedule`.

## Personal Access Token für die externen Trigger

Zwei „fine-grained" Personal Access Token (PAT) — ein widerrufener Token führt
dann nicht zum Ausfall beider externer Trigger. Die PATs des def-mirror
gelten nur für dessen Repo und können hier nicht wiederverwendet werden.

- *Resource owner*: `type-engineering`
- *Repository access*: nur `fire-risk-mirror`
- *Permissions*: **Actions: Read and write**
- Ablaufdatum festhalten. Ein abgelaufener PAT ist der wahrscheinlichste Grund,
  warum ein Auslöser still wegfällt.

Achtung: Der Test löst einen echten Lauf aus (die Tagessperre beendet ihn, wenn
bereits ein Stand vorliegt):

```bash
curl -i -X POST \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer $PAT" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/type-engineering/fire-risk-mirror/actions/workflows/mirror.yml/dispatches \
  -d '{"ref":"main"}'
```

Erwartet: `HTTP/2 204`. Alles andere ist ein Fehler.

## 1 · cron-job.org

Typische Ursachen, wenn ein Lauf ausbleibt oder fehlschlägt:

| Symptom im Verlauf | Ursache |
|---|---|
| keine Ausführungen | Job fehlt, ist deaktiviert oder wurde nach Fehlern automatisch abgeschaltet |
| 404 | falscher Pfad, oder der PAT sieht das Repo nicht |
| 401 | PAT abgelaufen oder `Bearer ` fehlt |
| 403 | PAT ohne *Actions: write*, oder `User-Agent` fehlt |
| 422 | Body fehlt oder `ref` falsch |
| Ausführung zur falschen Zeit | Zeitzone des Jobs steht auf Europe/Berlin statt UTC |

Soll-Einstellungen:

- URL: `https://api.github.com/repos/type-engineering/fire-risk-mirror/actions/workflows/mirror.yml/dispatches`
- Zeitplan: täglich 05:11, **Zeitzone UTC**
- *Advanced* → Request method: **POST**
- Headers:
  - `Accept: application/vnd.github+json`
  - `Authorization: Bearer <PAT>`
  - `X-GitHub-Api-Version: 2022-11-28`
  - `Content-Type: application/json`
  - `User-Agent: fire-risk-mirror-trigger`
- Request body: `{"ref":"main"}`
- *Notifications*: bei Fehlschlag und bei automatischer Deaktivierung
  benachrichtigen
- „Test run" ausführen, Ergebnis muss 204 sein

## 2 · Cloudflare Worker

Aus diesem Verzeichnis:

```bash
cd tools/trigger
npx wrangler login
npx wrangler secret put GITHUB_TOKEN   # zweiten PAT einfügen
npx wrangler deploy
```

Danach im Cloudflare-Dashboard unter *Workers → fire-risk-mirror-trigger →
Settings → Triggers* prüfen, dass der Cron `19 5 * * *` eingetragen ist.
Die Ausführungen und ihre Fehler stehen unter *Logs*.

Für den manuellen Test:

```bash
npx wrangler dev --test-scheduled
# in zweitem Terminal:
curl "http://localhost:8787/__scheduled?cron=19+5+*+*+*"
```

Das löst über die API gezielt einen Lauf aus.

## 3 · healthchecks.io

Dient der Benachrichtigung bei fehlenden oder fehlgeschlagenen Läufen. Die
Ping-URL gehört als Repository-Secret `HEALTHCHECK_PING_URL` in dieses Repo.

- Check öffnen → *Schedule* → **Cron**
- Cron-Ausdruck: `19 5 * * *`
- Time zone: **UTC**
- Grace time: **45 Minuten**

Damit kommt der Alarm um 06:04 UTC, wenn bis dahin kein „ok" eingetroffen ist.
Spätere „ok" der GitHub-Termine stören nicht; ein `/fail` aus einem späteren
Lauf löst allerdings ebenfalls einen Alarm aus — das ist gewollt.

Benachrichtigungskanal (E-Mail o. ä.) unter *Integrations* prüfen, sonst
alarmiert der Check ins Leere.
