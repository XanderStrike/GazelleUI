# API

set/get api key in settings ui, then call with bearer auth.

## Artist Search

```bash
curl -s \
  -H "authorization: bearer $GAZELLEUI_API_KEY" \
  "http://localhost:2020/api/v1/artists/search?q=boards%20of%20canada"
```

## Queue Download

Only requires the torrent id — the server looks up the rest from its cache (or fetches from the tracker).

```bash
curl -s -X POST \
  -H "authorization: bearer $GAZELLEUI_API_KEY" \
  -H "content-type: application/json" \
  -d '{"torrent_id": 123}' \
  "http://localhost:2020/api/v1/downloads"
```

## List Downloads

```bash
curl -s \
  -H "authorization: bearer $GAZELLEUI_API_KEY" \
  "http://localhost:2020/api/v1/downloads?status=queued&limit=10"
```

Query params:
- `status` — optional, `queued` or `downloaded`
- `limit` — optional, max 500, default 50

## Transmission state

When the Transmission settings are configured (host, port, optional login), torrents in
artist search results carry three extra fields:

- `local_state` — `seeding`, `complete`, `downloading`, or empty
- `local_ratio` — upload ratio from the client
- `local_queued` — true when the torrent is queued in GazelleUI but not yet in the client

`POST /api/v1/downloads` answers `409` with `error: already in transmission client`
instead of queueing a duplicate; `already queued` stays the answer for torrents that
are only in GazelleUI's own queue.
