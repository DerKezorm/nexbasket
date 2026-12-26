# The nexbasket API

Programs such as Home Assistant, n8n, a dashboard or your own scripts use the shopping lists over `/api/v1`. An API key
reads, or reads and writes.

**The promise.** What is under `/api/v1` stays as it is: new fields may come, nothing is renamed or taken away. A
change that would break a program goes to `/api/v2` beside it. Programs ignore fields they do not know.

## Switching it on

The API is off until the operator switches it on, under **Settings › Server › Connections › Interfaces**. Then every
account makes its own API keys under **Settings › My account › Connections › API keys**:

- An API key never does more than its account, and never sees more than the lists chosen for it. All lists, later ones
  too, has to be picked on purpose.
- A new API key runs out after 90 days; 30 days, a year or never can be picked.
- **Read** fetches lists and entries. **Read and write** also adds, changes, ticks off and removes entries, on lists the
  account may edit. Nothing under `/api/v1` makes, changes, shares or deletes a list.
- The key is shown once. nexbasket keeps only a checksum, and the key never reaches the log.
- The operator sees every key under **Settings › Server › Accounts** (never the key itself) and can block one. A blocked
  or deleted account has no working key.

## Asking

- `Authorization: Bearer nbak_…` on every request. A request that carries an `Origin` header is refused (`403
  origin_refused`): the API is for programs, not web pages.
- JSON in and out, UTF-8. Times are ISO 8601 in UTC.
- Lists have numbers, entries have ids as strings.
- At most 600 requests a minute per key; more answer `429 slow_down` with `Retry-After`.
- A list or an entry the key may not see answers like one that does not exist: `404 not_found`.

**Errors** look like `{"detail": {"code": "<code>", "message": "<English text>"}}`, plus `"fields"` inside `detail` for
`422 invalid_input`.

| Status | Code | Meaning |
|---|---|---|
| 401 | `api_off` | The operator has not switched the API on. |
| 401 | `token_invalid` | No valid API key (missing, unknown, run out, blocked). |
| 403 | `token_reads_only` | A change with a key that only reads. |
| 403 | `read_only` | The account may only look at this list. |
| 403 | `origin_refused` | The request came from a web page. |
| 404 | `not_found` | Not there, or not for this key. |
| 409 | `entry_bought` | A bought entry cannot be moved; open it again first. |
| 409 | `too_many_entries` | The list is full. |
| 422 | `invalid_input` | A field is wrong; `fields` names them. Unknown fields in a body are wrong too. |
| 429 | `slow_down` | Too many requests; see `Retry-After`. |

## `GET /api/v1/me`

Whose key it is: `{"id", "name", "display_name", "level": "read"|"write", "version", "features": ["lists", "entries",
"catalog"], "expires_at"}`. `features` names what this server offers; `expires_at` is null for a key that never runs out.

## Lists

### `GET /api/v1/lists`

```json
{ "lists": [{ "id": 3, "name": "Home", "icon": "shopping-cart", "color": "", "role": "owner", "writable": true,
              "shared": true, "open": 7, "new": 2 }],
  "open": 7 }
```

`open` of a list: how many entries are still to buy; `open` beside `lists`: the sum over all of them. `new`: how many of
those others put on since the account last looked. `role`: `owner`, `edit` or `view`; `writable` is false for `view`.
`icon` is a lucide name, `color` one of the fixed colours as `#rrggbb`, or empty.

### `GET /api/v1/lists/{id}`

One of them, the same shape.

### `GET /api/v1/lists/{id}/picks`

What the list offers to tap beside the catalog. A server that has it names `catalog` in `features`.

```json
{ "own": [{ "name": "Grandma's jam", "detail": "", "department": "pantry", "icon": "honey",
            "picture": "/food/honey.svg", "add": { "text": "Grandma's jam" } }],
  "often": [{ "name": "Eggs", "detail": "Free-range", "department": "dairy", "icon": "egg",
              "picture": "/food/egg.svg", "add": { "item": "egg", "kind": "Freiland" },
              "item": "egg", "count": 9 }] }
```

`own`: things somebody added to this list. `often`: what was on it at least twice, the most frequent first, 24 at most.
`department` is an id from the catalog.

## Catalog

### `GET /api/v1/catalog`

Every item the server knows, for a program that offers things to tap. The names are in the language of the account; it
changes only with a new version of the server (`version` in `/me`).

```json
{ "departments": [{ "id": "produce", "name": "Fruit & vegetables" }],
  "items": [{ "id": "apple", "name": "Apples", "detail": "", "department": "produce", "icon": "apple",
              "picture": "/food/apple.svg", "add": { "item": "apple" },
              "kinds": [{ "name": "Apples", "detail": "Elstar", "icon": "apple",
                          "picture": "/food/apple.svg",
                          "add": { "item": "apple", "kind": "Elstar" } }] }] }
```

`departments` stand in the order of a shop. `name` and `detail` are what the entry will show: a kind with a name of its
own has it as `name` ("Oat milk"), any other says in `detail` what it is. Send `add` of an item, a kind or a pick as it is to
`POST /api/v1/lists/{id}/entries`, and exactly that is on the list; other fields (`quantity`, `note`) may go with it.
`picture` as on an entry.

## Entries

An entry as `/api/v1` shows it, its names in the language of the account:

```json
{ "id": "…", "list_id": 3, "name": "Oat milk", "detail": "", "item": "milk",
  "quantity": 2, "unit": "l", "store": "Lidl", "note": "", "department": "Dairy & eggs",
  "icon": "milk", "picture": "/food/milk.svg",
  "added_by": "Alex", "added_at": "2026-12-24T09:12:03+00:00",
  "bought": false, "bought_by": null, "bought_at": null }
```

- `item`: the item of the catalog, null for free text. `detail`: the second
  line of its tile, or empty.
- `quantity`: null when none was given. `unit`: empty for pieces, else one of `g`, `kg`, `ml`, `l`, `pack`, `can`,
  `bottle`, `bunch`, `cup`, `jar`, `crate`, `net`.
- `picture`: where this server has the drawing of the entry, as an SVG and without a key; null when its `icon` is a symbol
  with a colour (`l:gift:berry`).
- `added_by`, `bought_by`: display names; null for somebody who is no longer on the list.

### `GET /api/v1/entries`

`{"entries": […], "total": 7, "more": false}`. All optional: `list_id` (without it, all lists the key sees), `state`
(`open`, the default, in the order they were put on; `bought`, the latest first), `limit` (1 to 500, 200 without it),
`offset`.

### `GET /api/v1/entries/{id}`

One entry.

### `POST /api/v1/lists/{id}/entries`

```json
{ "text": "2l oat milk @Lidl", "note": "the blue one" }
```

`text` as a person types it, in German or English: item, icon, department, quantity, unit and store are found from it.
`quantity`, `unit` and `store` as fields of their own win over the text. Instead of `text`, `item` with
or without `kind` names something of the catalog, as `add` there has it. `id` (8 to 36 letters, digits and dashes): an
id of your own; the same request sent twice then adds nothing twice, also where the first one only counted up what was
there. Send it again after a lost answer. nexbasket knows the `id` as long as the entry is there, and for 30 days when it
only counted up.

The answer is `{"entry": {…}, "merged": false, "repeated": false}`. `merged`: the same thing was on the list already and
counts up; the answer has that entry's id, not yours. `repeated`: the `id` was there already and nothing was done;
`entry` is the one it made or counted up, as it is now.

### `PATCH /api/v1/entries/{id}`

Changes only the fields you send: `name` (found anew, as `text` above), `quantity` (null clears it), `unit`, `store`,
`note`, `bought` (true ticks it off, false opens it again), `list_id` (moves an open entry to another list; where the
same thing is there already, it counts up and the answer has that entry's id).

### `DELETE /api/v1/entries/{id}`

Takes the entry off its list without buying it: `204`. The list's history keeps what was removed.
