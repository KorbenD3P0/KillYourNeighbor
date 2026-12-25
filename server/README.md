# Kill Your Neighbor: online server

A small WebSocket server (`/ws`, plus `/health`) so friends can play the card game from phones and computers
with a game code. The server owns the game: clients send intents, and each connection only ever receives its
own seat's view (own hand plus public facts).

- `rooms.py`: lobby, seats, match scoring, CPU/autopilot driver, saving/restoring games, and `Room.build_state()`, the single place game data is packaged for a recipient.
- `store.py`: saved "take your time" games (one private JSON file each).
- `server.py`: aiohttp app, Origin check, rate limits, message dispatch.
- `tests/`: `python3 -m unittest discover -s server/tests` from the repo root (needs `aiohttp`); `e2e_browser.py` is an optional Playwright test.
- The rules come from `engine.py`, `cpu.py` and `settings.py` in the repo root, so the terminal game and the server share one rulebook.

## Protocol (JSON)
Client to server: `create {name, code?, cpus?, startEffects?, losingScore?, decks?, mode?, seats?, turnLimit?}`, `join {code, name}`, `rejoin {code, token}`,
`claim {code, key, name}` (take an open seat in a take-your-time game), `watch {code}` (table screen: public view only), then `config {cpus?, startEffects?, losingScore?, decks?}`, `start`,
`act {action}` (`{"type":"play","index":i}` / `{"type":"draw"}` / `{"type":"suit","suit":"Hearts"}`; also, at any time and not turn-bound, `{"type":"knock"}` and `{"type":"callout","target":seat}`),
`chat {text}`, `emote {emote}`, `renew {seat}`, `mute {seat, on}`, `chatoff {off}`, `next`, `rematch`, `kick {seat}`, `skip`, `reissue {seat}`, `leave`, `ping`, `games {games}`, `profile_new {name}`, `profile_get {id, secret, limit?, before?}`, `profile_rename {id, secret, name}`, `profile_delete {id, secret}` (these five work in or out of a room) and, in a room, `bind {id, secret}` (see Profiles below). In a live game only the host may config/start/kick/next/rematch; `skip` and `reissue` are host-only take-your-time tools.
Server to client: `hello` (carries the private token, sent once), `lobby`, `state`, `chat`, `chatlog`, `watching`, `emote`, `error`,
`kicked`, `left`, `replaced`, `closed`, `games`, `profile`, `profile_deleted`, `bound`, `pong`.

## Rules of the room
- Humans are never counted up front: they join with the code. The host picks CPUs (0 is fine with 2+ humans), start effects and the losing score (50-1000, default 300) and the number of decks (1-8, default 1; more decks means more 2s and Jokers, so more penalties).
- Random codes are 4 letters (no I/O). A host may choose a custom 6-20 character code; a joiner can never create a room by typing one.
- A table seats at most `MAX_PLAYERS` (settings.py, 4). Rooms lock when the first round starts; players return with their token (`rejoin`).
- A disconnected player's turn waits 45 s, then autopilot plays for them until they return. Leaving mid-game hands the seat to a CPU.

## "Take your time" games (`mode: "slow"`)
For friends who cannot all be online at once: play a turn, close the page, come back when it is your turn.
- The game starts at once on `create`, with `seats` people (1 to `MAX_PLAYERS`, you included) plus `cpus`. There is no lobby.
  The host plays straight away; every other people-seat is open until claimed.
- The host receives one single-use `key` per open seat (only the host's `state` carries `invites`). Each person opens their own link
  (`?code=...&key=...`), sends `claim`, and gets a private token the host never sees. Joining by code alone is refused.
  `reissue` (host) signs a seat's holder out and makes a fresh key; whoever claims it sees that seat's hand, so use it only for lost links.
- Nobody is ever auto-played for being away. The game waits, however long, unless the host set `turnLimit` (12, 24 or 72 hours): then a
  CPU plays that one overdue turn. `skip` (host) has a CPU play the current away player's turn now. `kick` on an open seat gives it to a CPU.
- Anyone seated may start the next round or a rematch (the host may be away for days).
- Games are saved after every change under `KYN_DATA_DIR` (one 0600 file each, directory 0700; they contain every hand, so treat the folder
  as private), survive restarts, and are deleted after 14 days with no activity or when everyone leaves. A restart never counts against a turn clock.
  Live games stay in memory only.

- Limits: 10 wrong-code guesses/min/IP, 8 rooms created/10 min/IP, 10 sockets/IP, 40 messages/10 s/socket, 4 KB messages, 50 rooms, 2 h idle / 10 min empty expiry.
- Live games are in memory only: a restart ends them. Take-your-time games are saved and come back.

## Run
    pip install -r server/requirements.txt
    KYN_DEV=1 python3 server/server.py     # local testing (skips the Origin check)

Settings: `KYN_DATA_DIR` (saved games; default `server/data`), `KYN_HOST`, `KYN_PORT` (default 127.0.0.1:8791), `KYN_ALLOWED_ORIGINS` (comma list of site origins that may connect).
Put it behind a TLS-terminating proxy or tunnel for real use. `kyn-server.service.example` is a systemd template.

## The knock rule
Play down to 1 card and you must knock before the next player plays or draws. A player who didn't is "caught"
until they act again; a call-out against a caught player makes that player's next turn draw-only (at once if it is
already their turn). The state never says who is caught, so noticing is the players' job; the Knock and "Did not knock"
buttons are always on screen. A knock with more than 1 card, or a call-out of someone who isn't caught, is free the
first time in a round and costs the offender a penalty card each time after. A player who has knocked on their last
card and is then skipped (a 4, or a King with two players) also has a draw-only next turn. CPUs knock, except for a
`Config.cpu_forget` (default 20%) chance of a lapse; a lapsing CPU waits `Config.callout_window` seconds (4 s) before
its next move so people can call it out. A CPU playing for an absent person (autopilot, host Skip, turn limit) never forgets.
Engine: `Game.knock(seat)`, `Game.callout(caller, target)`; the state is saved with the game.

## One link for the group (take your time)
The host's `state` carries `shareKey` as well as the per-seat `invites`. `claim` with the share key takes the lowest open
seat, so one link in a group chat fills the table in arrival order; per-seat keys still reserve a particular seat. The
share key exists only while a seat is open, is saved with the game, and the host can replace it with `reissue {seat:"share"}`.
Wrong keys of either kind count against the per-IP guess limit.

## Table talk
`chat {text}` from any seated player (lobby or game) reaches everyone at the table and every table screen as
`chat {name, seat, text, ts}`; table screens can read but not write. Text is plain (control and direction-override
characters stripped, 200 characters), at most 6 messages per player per 10 s. The last 100 messages are kept, sent as
`chatlog` to anyone who joins, rejoins, claims a seat or opens a table screen, and saved with take-your-time games.

## Taking over a CPU's seat
Once a game has started (live or take-your-time), every CPU seat has a single-use takeover key, sent in `state.takeovers`
to the host only. Someone who opens `?code=...&key=...` and sends `claim` becomes that seat: they get its current hand, points
and round wins, and a CPU never moves for them (a CPU already "thinking" about that seat is ignored). Everyone sees a note in
the chat. The host can replace a link with `renew {seat}`. A seat that a person leaves (or is removed from) turns into a CPU
and gets its own link. Keys are saved with take-your-time games. Round wins and points carry over; the game does not track
losses beyond the match-ending score. After a live rematch, only the real CPUs are counted in the lobby: people who took a seat are players.

## Moderating chat
Host only: `mute {seat, on}` silences one player's chat for everyone (a muted player's `chat` gets an error and nothing is sent),
and `chatoff {off}` turns table chat off for everybody, host included, with a note in the chat. Both work in the lobby and in a game
(in the lobby `seat` is the player's list position). State carries `chatOff` and `youMuted` for everyone, and `muted` (a list of
seats) for the host only. Mutes and the chat switch are saved with take-your-time games. A person who takes over a CPU's seat starts unmuted.
Hiding someone's messages just for yourself is done in the page, not on the server.

## My games
`games {games: [{code, token}, ...]}` (at most 20) asks about games a person has already joined, so the app can list them without
opening a socket per game. The reply is `games {games: [...]}`, in the same order. A game whose code is unknown or whose token no
longer matches comes back as `{code, gone: true}` (a miss reveals nothing else). Otherwise each entry has `code`, `stage`, `mode`,
`round`, `names`, `seat`, `host`, `yourTurn`, `turnName`, `turnSecondsLeft`, `total`, `wins`, `losingScore` and `online`: public facts
and that person's own seat only, never a hand or a token. Misses do not count against the join-guess limit; tokens are too long to guess.

## Profiles and game history
A profile is optional: guests play exactly as before. `profile_new {name}` makes one and replies `profile {id, name, stats, history, secret}`;
the `secret` is sent only in that one reply and is stored only as a hash, so it cannot be recovered (it is the person's login: it is what
moves a profile to a new device). `id` is a short public code (8 characters, no 0/O/1/I). Open a profile with `profile_get {id, secret,
limit?, before?}`: `stats` is `{games, won, lost, roundsWon, bestWinningScore}` and `history` lists finished matches newest first (up to 50 a
page; pass an earlier entry's `id` as `before` for older ones), each with the code, mode, rounds, the profile's score, win flag and the other
seats' names, scores and results. `profile_rename` and `profile_delete {id, secret}` change or remove it; deleting removes the profile and
its name from every recorded game (other players' rows stay, showing "Player").

`profile` replies also carry `achievements`: a fixed-order list of `{id, name, text, goal, progress, done, earned}` (`earned` is the end time
of the match that completed it). They are worked out from the profile's finished matches on every read (`achievements.py`), so nothing extra
is stored, older profiles get them retroactively, and deleting a profile removes them.

To have a game counted, a person sends `bind {id, secret}` after joining (it works for create, join, claim and rejoin alike); the reply is
`bound {id, name}`. A profile can sit at a table only once. When a match ends the server records it if at least one seat has a profile;
guest-only matches are never stored. The bound profile is saved with take-your-time games, so it survives restarts.

Storage: `profiles.db` (SQLite) inside `KYN_DATA_DIR`, created `0600`. If the data folder is unusable, profiles are switched off (live
games are unaffected). Limits: 10 profiles per address per hour, and 10 wrong secrets per address per minute.

## Circles and leaderboards
A circle is a small group of profiles (friends, family, a house) with a shared leaderboard. Every circle message carries the person's
`id` and `secret`, so only members can see a circle. Replies are `circle {id, name, code, owner, board}` for one circle and
`circles {circles:[{id, name, code, owner, members}]}` for a list.

| message | does | reply |
|---|---|---|
| `circle_new {name}` | make a circle; you are its owner | `circle` |
| `circle_join {code}` | join with the circle's six character code (case and spaces ignored) | `circle` |
| `circle_list` | the circles you are in | `circles` |
| `circle_get {circle}` | one circle and its board | `circle` |
| `circle_leave {circle}` | leave | `circles` |
| `circle_remove {circle, member}` | owner removes someone (`member` is their profile id) | `circle` |
| `circle_rename {circle, name}` | owner renames | `circle` |

`board` has one row per member: `{id, name, you, owner, rank, games, won, lost, roundsWon, bestWinningScore}`. Only matches where **two or
more members sat at the same table** count, so it measures how people do against each other, not how much anyone plays alone against CPUs.
Ranking is most wins, then fewer games; equal records share a rank. Members see each other's display names and these numbers, nothing else.

Limits: 30 people per circle, 10 circles per profile, 10 wrong codes per address per minute. If the owner leaves, the longest-standing member
takes over; the last person out deletes the circle. Deleting a profile removes it from its circles.

## Moving to another device (transfer codes)
`handoff_new {id?, secret?, games?:[{code, token}]}` bundles a profile and/or current seats under a one-time code and replies
`handoff {code, expires, profile, games}`. The profile secret is checked; seats are only included if the token really holds that seat in
a running game (made-up ones are dropped; with nothing valid to move it is an error). On the new device, `handoff_claim {code}` replies
`handoff_data {profile:{id, secret, name}|null, games:[{code, token, name}]}` and the code is forgotten.

A code is 8 characters (case, spaces and dashes ignored), works once and expires after 10 minutes. The contents are logins, so they are
held in memory only (a restart discards every code) and never written to disk. Limits: 10 codes per address per 10 minutes, 10 wrong
codes per address per minute, 500 outstanding. The same seat token then works on both devices; whichever connected last holds the seat
and the other is told the game was opened somewhere else.

## Turn notifications (phones)
In take-your-time games, a person who is away can be nudged when it becomes their turn. A phone registers a push token against a seat it
holds, proving it with that seat's own token, so guests are covered and no profile is needed:

| message | does | reply |
|---|---|---|
| `push_status` | whether the server can send notifications at all | `push_status {enabled}` |
| `push_register {code, token, device}` | register a phone (an FCM token, 20 to 1024 characters) for the seat | `push_registered {code}` |
| `push_unregister {code, token, device}` | stop notifying that phone for the seat | `push_unregistered {code}` |

When the turn passes to a registered person who is not connected (and not on autopilot), the room sends one message, "It's your turn in game
CODE", with data `{type: "turn", code}`: no hands, names or chat. At most one a minute per person, and at most five phones per seat (the
oldest is dropped). A token Google reports as dead is forgotten. Tokens are saved with the game and go with it when the game ends.

Sending uses Firebase Cloud Messaging with a Google service account. Put its JSON key at `fcm-service-account.key` inside `KYN_DATA_DIR`
(mode `600`; the name deliberately does not end in `.json`, so saved-game loading ignores it), or set `KYN_FCM_SERVICE_ACCOUNT` to a path. Without it `push_status` says `enabled: false` and registrations are refused, so apps never promise a
notification the server can't send. Needs the `cryptography` package.

## Emotes
`emote {emote}` is a one-tap reaction from a seated player; everyone at the table, and any table screen, gets
`emote {seat, name, emote}` (`seat` is null in the lobby, before seats are dealt; `name` always says who). `emote` must be one of `EMOTES` in
`rooms.py` (`clap`, `wince`, `toast`, `laugh`, `angel`, `fire`, `zzz`, `gg`); the clients draw the picture. The chat rules apply: a table screen
cannot react, a muted player cannot, and the host turning chat off turns reactions off too. At most 4 per player per 8 seconds. Nothing is
stored and a reaction does not count as room activity, so it never fills the chat log or keeps an idle room open.

## Browser notifications (Web Push)
The same "it's your turn" nudge also reaches browsers (Chrome, Edge, Firefox, Safari on a Mac, and Safari on an iPhone once the site is added to
the Home Screen). A page subscribes with the browser's push service and sends the subscription with `push_register {code, token, device}`, where
`device` is `"web:" + base64url(JSON {e: endpoint, p: p256dh, a: auth})` (`webpush.make_device`). It is stored with the seat exactly like a phone
token, so cooldown, away-only delivery and dropping dead devices all behave the same. `push_status` also answers `web` (are browser
notifications on?) and `vapidKey` (the public key a page passes to `pushManager.subscribe`).

The server posts to an address a client chose, so it only ever contacts the browser makers' push services (`webpush.endpoint_allowed`:
https, default port, no credentials, and only Google, Mozilla, Apple and Microsoft hosts); anything else is refused at registration and
never contacted. Messages are encrypted to the browser's key (RFC 8291) and signed with our own VAPID key (RFC 8292), which is made on first
start as `webpush-vapid.key` in `KYN_DATA_DIR` (mode `0600`, not `.json`, so saved-game loading ignores it). `KYN_WEBPUSH=off` turns it off;
`KYN_WEBPUSH_SUBJECT` sets the contact URL in our VAPID claim (default `https://dienamic-engine.com/kyn/`).

