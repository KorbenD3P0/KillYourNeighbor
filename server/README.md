# Kill Your Neighbor: online server

A small WebSocket server (`/ws`, plus `/health`) so friends can play the card game from phones and computers
with a game code. The server owns the game: clients send intents, and each connection only ever receives its
own seat's view (own hand plus public facts).

- `rooms.py`: lobby, seats, match scoring, CPU/autopilot driver, and `Room.build_state()`, the single place game data is packaged for a recipient.
- `server.py`: aiohttp app, Origin check, rate limits, message dispatch.
- `tests/`: `python3 -m unittest discover -s server/tests` from the repo root (needs `aiohttp`); `e2e_browser.py` is an optional Playwright test.
- The rules come from `engine.py`, `cpu.py` and `settings.py` in the repo root, so the terminal game and the server share one rulebook.

## Protocol (JSON)
Client to server: `create {name, code?, cpus?, startEffects?, losingScore?, decks?}`, `join {code, name}`, `rejoin {code, token}`,
`watch {code}` (table screen: public view only), then `config {cpus?, startEffects?, losingScore?, decks?}`, `start`,
`act {action}` (`{"type":"play","index":i}` / `{"type":"draw"}` / `{"type":"suit","suit":"Hearts"}`),
`next`, `rematch`, `kick {seat}`, `leave`, `ping`. Only the host may config/start/kick/next/rematch.
Server to client: `hello` (carries the private token, sent once), `lobby`, `state`, `watching`, `error`,
`kicked`, `left`, `replaced`, `closed`, `pong`.

## Rules of the room
- Humans are never counted up front: they join with the code. The host picks CPUs (0 is fine with 2+ humans), start effects and the losing score (50-1000, default 300) and the number of decks (1-8, default 1; more decks means more 2s and Jokers, so more penalties).
- Random codes are 4 letters (no I/O). A host may choose a custom 6-20 character code; a joiner can never create a room by typing one.
- A table seats at most `MAX_PLAYERS` (settings.py, 4). Rooms lock when the first round starts; players return with their token (`rejoin`).
- A disconnected player's turn waits 45 s, then autopilot plays for them until they return. Leaving mid-game hands the seat to a CPU.
- Limits: 10 wrong-code guesses/min/IP, 8 rooms created/10 min/IP, 10 sockets/IP, 40 messages/10 s/socket, 4 KB messages, 50 rooms, 2 h idle / 10 min empty expiry.
- State is in memory only: a restart ends games in progress.

## Run
    pip install -r server/requirements.txt
    KYN_DEV=1 python3 server/server.py     # local testing (skips the Origin check)

Settings: `KYN_HOST`, `KYN_PORT` (default 127.0.0.1:8791), `KYN_ALLOWED_ORIGINS` (comma list of site origins that may connect).
Put it behind a TLS-terminating proxy or tunnel for real use. `kyn-server.service.example` is a systemd template.
