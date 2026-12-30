# nexbasket

Shared shopping lists for a family or a small group, self-hosted: an alternative to Bring. Type what you need and the
matching icon finds itself. "Schimmelkäse" becomes cheese, "Toastbrot" and "Brot Toast" both become bread of the kind
toast, and quantity, unit and store come from the same line ("2l Hafermilch @Lidl"). What the app does not know stays
as free text until somebody gives it an icon; from then on the server knows the word for everybody.

![The start page: a box to add to any list, what is bought often, what to buy again, the lists with their members and who does the shopping](docs/screenshots/home.png)

*The start page to shop from: add to any list in one line, put back what you buy often, and see what is open, what
others added since your last visit and who did the shopping this month.*

![A shared list in the dark look: tiles by department, each with the person who added it, quantities, kinds, a store and notes](docs/screenshots/list.png)

*A list shared by three people, here in the dark look. Tap a tile when it is in the basket; every open device follows
at once.*

<p>
  <img src="docs/screenshots/phone.png" alt="Adding on a phone: the word Schimmelkäse is recognised as cheese of the kind blue cheese, with the other kinds to pick from" width="30%">
</p>

*On a phone: "Schimmelkäse" is recognised as blue cheese, the other kinds are one tap away.*

![Statistics across all lists: purchases in the year, the number one item, the busiest month, and a table of who added, bought and removed what](docs/screenshots/stats.png)

*Statistics across all lists or for one: per year and month, highlights, and who added, bought and removed what.*

## What is there

- **The icon finds itself.** About 90 items in 13 departments with their kinds, named in German and English. Plurals,
  compound words ("Schimmelkäse"), the words in any order ("Brot Toast") and typos are recognised. Quantity, unit and
  store come from the same line.
- **Learns for everybody.** Give an unknown entry an icon once, and the word gets it on every list of the server. A list
  can also have items of its own, which only its members see.
- **Several lists,** each with a symbol and a colour, shared with accounts on the same server to edit or only to look
  at. A mail tells the person, unless they switched it off.
- **Tap a tile when it is in the basket,** hold it (or right-click it) for the details: quantity, kind, a note, the
  store, another icon, moving it to another list. Changes reach every open device at once.
- **Bought often, favourites and the history** of what was bought or deleted, to put things back with one tap.
- **A start page to shop from,** with a box that adds to any list and what happened lately.
- **Statistics** per list and across all lists: purchases per month and per day, what was bought most, by department
  and weekday, the year in review, and who added, bought and removed what.
- **On iPhone and iPad** with the nexbasket app, paired with a QR code; widgets follow the lists without opening the
  app. The app is not in the App Store yet.
- **For programs and AI tools:** an API under `/api/v1` and an MCP access at `/api/mcp`, each with keys that only read
  or also write, for all your lists or some of them. Both are off until the operator switches them on. See
  [For programs](#for-programs).
- **Accounts and operation** as in every nex app: invitations, sign-in with a password, passkeys or an OpenID Connect
  provider such as authentik, a second factor, mail, backups, a log, update checks, light and dark, installable
  as a web app.
- **In German, English and French,** and in any other language you add with a file of your own. The names of the items
  and departments are German or English so far.

## Start

```yaml
services:
  nexbasket:
    image: ghcr.io/derkezorm/nexbasket:latest
    container_name: nexbasket
    restart: unless-stopped
    ports:
      - "8740:8000"
    volumes:
      - ./data:/data
    environment:
      PUID: 1000
      PGID: 1000
      TZ: Europe/Berlin
```

The [docker-compose.yml](docker-compose.yml) in this repository has the same service with every option explained.

Open `http://<your-host>:8740` and create the first account: it becomes the operator and needs the setup code from the
log (`docker logs nexbasket`), or the one set in `NEXBASKET_SETUP_TOKEN` (16 characters at least). Further accounts come
by invitation. nexbasket runs at the root of its address, never under a subpath.

Locked out as the operator? A link to set a new password comes from inside the container:

```
docker exec -u nexbasket nexbasket python -m app.emergency reset-link <username or email>
```

## For programs

Both ways are off until the operator switches them on under **Settings › Server › Connections › Interfaces**. Then
every account makes its own keys under **Settings › My account › Connections**. A key acts as its account and never sees
more; it reads, or reads and writes, and can be limited to some lists. On a list shared with you only to look at, a key
only looks too.

**The API** is for scripts, Home Assistant or a dashboard. How many things are still to buy, over all lists:

```sh
curl -H "Authorization: Bearer nbak_…" https://basket.example.com/api/v1/lists
```

[docs/api.md](docs/api.md) describes every route.

**AI tools (MCP)** connect at `https://<your address>/api/mcp`: a program that can sign in by itself (OAuth) asks for
your consent on a page of nexbasket, any other takes an MCP key as a Bearer token.

| Tool | |
|---|---|
| `list_lists` | reads: your lists with the number of open entries, and their sum |
| `list_entries` | reads: what is to buy on one list or on all, or what was bought |
| `add_entry` | adds one thing, typed as a person would ("2l oat milk @Lidl") |
| `update_entry` | changes name, quantity, unit, store or note, or moves the entry to another list |
| `check_entry` | ticks an entry off as bought, or opens it again |
| `remove_entry` | takes an entry off without buying it |

For every key you set per tool whether it may be used, must ask first or is off. A call that asks waits for your yes
under **Connections**, for 24 hours; a mail tells you where the server sends mail. No tool makes, renames, shares or
deletes a list.

## Backups

A backup holds accounts, lists with their entries, members and history, learned words, favourites, the keys of
programs (as checksums) and all settings.

## Settings

| Variable | Meaning |
|---|---|
| `NEXBASKET_DATA_DIR` | Database, backups, logs, added languages. In the container `/data`. A local disk, never a network share. |
| `NEXBASKET_SETUP_TOKEN` | The code the first account needs, at least 16 characters. Without it nexbasket makes one at every start until it is set up and writes it to the log. |
| `NEXBASKET_SECOND_FACTOR_OFF` | Emergency only: `true` asks nobody for a second factor until it is removed. The log warns while it is set. |
| `NEXBASKET_PUBLIC_URL` | The address people reach nexbasket under (invitation links, the providers' redirect). Can also be set in the interface, which wins. |
| `NEXBASKET_TRUSTED_PROXIES` | Addresses or networks of reverse proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` count. |
| `NEXBASKET_OPERATOR_NETWORKS` | Networks the operator's settings may be changed from. Empty: from anywhere. |
| `NEXBASKET_SECRET_KEY` | The key for the server's own secrets. Empty: a random one in the data folder. |
| `NEXBASKET_SESSION_DAYS` | How long a sign-in in the browser lasts, in days (30). |
| `NEXBASKET_COOKIE_SECURE` | `auto`, `true` or `false`: whether the sign-in cookie needs https. |
| `NEXBASKET_LOG_LEVEL` | Overrides the log level set in the interface: `quiet`, `normal`, `detailed`, `trace`. |
| `NEXBASKET_COOKIE_SUFFIX` | Keeps the sign-ins of two instances on one host apart. |
| `NEXBASKET_PUSH_RELAY` | The relay that hands notices to Apple for the iPhone and iPad app (`https://push.nexapps.dev`). It sees only what is encrypted for the device. Empty: nothing goes out. |
| `NEXBASKET_API_DOCS` | `true` serves `/api/docs` and `/api/openapi.json`. |
| `TZ` | The server's time zone; backups run in it. |
| `PUID`, `PGID` | Who owns the files in the data folder. |

A variable with a wrong value stops the start with a line in the log that names it and the values it takes. So does a
data folder that is missing or that nexbasket cannot write to.

## Development

```sh
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
NEXBASKET_DATA_DIR=../data-dev .venv/bin/uvicorn app.main:app --port 8742
cd frontend && npm ci && npm run dev    # http://127.0.0.1:5740
```

Checks: `pytest -q -n 4` and `ruff check .` in `backend`, `npx vitest run`, `npm run lint` and `npm run build` in
`frontend`.

## Licence

AGPL-3.0, see `LICENSE`. What nexbasket ships or depends on, with its licence, is listed in
[THIRD-PARTY.md](THIRD-PARTY.md).
