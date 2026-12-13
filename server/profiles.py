"""Player profiles and finished-game history, kept in one small SQLite file.

A profile is optional: guests play exactly as before. A profile is an id (public, short), a secret (private, shown once
to the person who made it; only its hash is stored) and a display name. Finished matches are recorded with each seat's
name, score and result, and a profile's stats are worked out from those rows. Deleting a profile removes it and its
name from every game it appears in (the other players' rows stay, with that seat shown as "Player").
"""
import hashlib
import hmac
import secrets
import sqlite3
import time

import achievements

ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # no 0/O/1/I: ids get read aloud and typed
ID_LENGTH = 8
NAME_MAX = 16
HISTORY_DEFAULT = 20
HISTORY_MAX = 50

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, name TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, ended REAL NOT NULL, mode TEXT NOT NULL,
    rounds INTEGER NOT NULL, losing_score INTEGER NOT NULL, decks INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS game_players (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE, seat INTEGER NOT NULL, name TEXT NOT NULL,
    profile_id TEXT, cpu INTEGER NOT NULL, total INTEGER NOT NULL, wins INTEGER NOT NULL, won INTEGER NOT NULL,
    PRIMARY KEY (game_id, seat));
CREATE INDEX IF NOT EXISTS game_players_profile ON game_players(profile_id);
CREATE TABLE IF NOT EXISTS round_players (
    code TEXT NOT NULL, match TEXT NOT NULL, round INTEGER NOT NULL, ended REAL NOT NULL, mode TEXT NOT NULL,
    seat INTEGER NOT NULL, name TEXT NOT NULL, profile_id TEXT, cpu INTEGER NOT NULL, points INTEGER NOT NULL, won INTEGER NOT NULL,
    PRIMARY KEY (code, match, round, seat));
CREATE INDEX IF NOT EXISTS round_players_profile ON round_players(profile_id);
"""


class ProfileError(Exception):
    """A problem to report to the person who asked (bad secret, unknown profile, bad name)."""


def _hash(secret):
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def clean_profile_name(raw):
    if not isinstance(raw, str):
        raise ProfileError("Enter a name.")
    name = " ".join("".join(ch for ch in raw if ch.isprintable()).split())[:NAME_MAX].strip()
    if not name:
        raise ProfileError("Enter a name.")
    return name


class Profiles:
    def __init__(self, path=":memory:", now=time.time):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.now = now
        self.before_delete = []         # callables taking a profile id, run before its profile is removed (circles use this)

    def close(self):
        self.db.close()

    # ------------------------------------------------------------ profiles

    def create(self, name):
        """Make a profile. Returns {id, secret, name}; the secret is never retrievable again."""
        name = clean_profile_name(name)
        secret = secrets.token_urlsafe(24)
        for _ in range(20):
            pid = "".join(secrets.choice(ID_ALPHABET) for _ in range(ID_LENGTH))
            try:
                with self.db:
                    self.db.execute("INSERT INTO profiles (id, secret_hash, name, created) VALUES (?,?,?,?)",
                                    (pid, _hash(secret), name, self.now()))
                return {"id": pid, "secret": secret, "name": name}
            except sqlite3.IntegrityError:
                continue
        raise ProfileError("Could not make a profile. Try again.")

    def check(self, pid, secret):
        """The profile's name if the id and secret match, else None. Constant-time on the secret."""
        if not isinstance(pid, str) or not isinstance(secret, str):
            return None
        row = self.db.execute("SELECT secret_hash, name FROM profiles WHERE id = ?", (pid,)).fetchone()
        wanted = row[0] if row else _hash("")           # compare something either way: no timing tell for unknown ids
        ok = hmac.compare_digest(wanted, _hash(secret))
        return row[1] if (row and ok) else None

    def require(self, pid, secret):
        name = self.check(pid, secret)
        if name is None:
            raise ProfileError("That profile could not be opened. Check the code and try again.")
        return name

    def rename(self, pid, secret, name):
        self.require(pid, secret)
        name = clean_profile_name(name)
        with self.db:
            self.db.execute("UPDATE profiles SET name = ? WHERE id = ?", (name, pid))
        return name

    def delete(self, pid, secret):
        """Remove the profile and its name from every recorded game. Other players' rows stay."""
        self.require(pid, secret)
        for hook in self.before_delete:
            hook(pid)
        with self.db:
            self.db.execute("UPDATE game_players SET profile_id = NULL, name = 'Player' WHERE profile_id = ?", (pid,))
            self.db.execute("UPDATE round_players SET profile_id = NULL, name = 'Player' WHERE profile_id = ?", (pid,))
            self.db.execute("DELETE FROM profiles WHERE id = ?", (pid,))

    # ------------------------------------------------------------ results

    def record(self, rec):
        """Save a finished match. Only matches with at least one profile in them are kept.
        rec: {code, ended?, mode, rounds, losingScore, decks, seats: [{seat, name, profile, cpu, total, wins, won}]}"""
        if not any(s.get("profile") for s in rec["seats"]):
            return None
        with self.db:
            cur = self.db.execute(
                "INSERT INTO games (code, ended, mode, rounds, losing_score, decks) VALUES (?,?,?,?,?,?)",
                (rec["code"], rec.get("ended", self.now()), rec["mode"], rec["rounds"], rec["losingScore"], rec["decks"]))
            gid = cur.lastrowid
            self.db.executemany(
                "INSERT INTO game_players (game_id, seat, name, profile_id, cpu, total, wins, won) VALUES (?,?,?,?,?,?,?,?)",
                [(gid, s["seat"], s["name"], s.get("profile"), int(bool(s["cpu"])), s["total"], s["wins"], int(bool(s["won"])))
                 for s in rec["seats"]])
        return gid

    def record_round(self, rec):
        """Save one finished round, so stats move after every round and not only when a whole match ends. Only rounds
        with at least one profile in them are kept; the same round is never saved twice.
        rec: {code, match, round, ended?, mode, seats: [{seat, name, profile, cpu, points, won}]}"""
        if not any(s.get("profile") for s in rec["seats"]):
            return False
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO round_players (code, match, round, ended, mode, seat, name, profile_id, cpu, points, won) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [(rec["code"], rec["match"], rec["round"], rec.get("ended", self.now()), rec["mode"], s["seat"], s["name"],
                  s.get("profile"), int(bool(s["cpu"])), s["points"], int(bool(s["won"]))) for s in rec["seats"]])
        return True

    def _round_counts(self, pid):
        """(rounds played, rounds won) from the round-by-round records."""
        played, won = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(won),0) FROM round_players WHERE profile_id = ?", (pid,)).fetchone()
        return played, won

    def stats(self, pid):
        row = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(won),0), COALESCE(SUM(wins),0), COALESCE(SUM(rounds),0), "
            "MIN(CASE WHEN won=1 THEN total END) FROM game_players gp JOIN games g ON g.id = gp.game_id "
            "WHERE gp.profile_id = ?", (pid,)).fetchone()
        games, won, match_rounds_won, match_rounds, best = row
        played, rounds_won = self._round_counts(pid)
        # matches saved before round-by-round records existed only know their round wins, so never report fewer than those
        return {"games": games, "won": won, "lost": games - won, "roundsWon": max(rounds_won, match_rounds_won),
                "roundsPlayed": max(played, match_rounds), "bestWinningScore": best}

    def achievements(self, pid):
        """This profile's achievements, worked out from its finished matches (see achievements.py)."""
        rows = self.db.execute(
            "SELECT g.ended, g.mode, g.rounds, me.won, me.wins, "
            "(SELECT COUNT(*) FROM game_players WHERE game_id = g.id), "
            "(SELECT COUNT(*) FROM game_players WHERE game_id = g.id AND cpu = 0) "
            "FROM games g JOIN game_players me ON me.game_id = g.id AND me.profile_id = ? ORDER BY g.id", (pid,)).fetchall()
        return achievements.compute([
            {"ended": e, "mode": mode, "rounds": r, "won": bool(w), "wins": wins, "players": n, "people": h}
            for e, mode, r, w, wins, n, h in rows],
            round_wins=[t for (t,) in self.db.execute(
                "SELECT ended FROM round_players WHERE profile_id = ? AND won = 1 ORDER BY ended, round", (pid,))])

    def history(self, pid, limit=HISTORY_DEFAULT, before=None):
        """This profile's finished matches, newest first. `before` (a game id from an earlier page) pages backwards."""
        limit = max(1, min(int(limit), HISTORY_MAX))
        args = [pid]
        extra = ""
        if before is not None:
            extra = " AND g.id < ?"
            args.append(int(before))
        rows = self.db.execute(
            "SELECT g.id, g.code, g.ended, g.mode, g.rounds, g.losing_score, me.total, me.wins, me.won "
            "FROM games g JOIN game_players me ON me.game_id = g.id AND me.profile_id = ?" + extra +
            " ORDER BY g.id DESC LIMIT ?", args + [limit]).fetchall()
        out = []
        for gid, code, ended, mode, rounds, losing, total, wins, won in rows:
            others = self.db.execute(
                "SELECT name, cpu, total, won FROM game_players WHERE game_id = ? AND profile_id IS NOT ? ORDER BY seat",
                (gid, pid)).fetchall()
            out.append({"id": gid, "code": code, "ended": ended, "mode": mode, "rounds": rounds, "losingScore": losing,
                        "total": total, "roundWins": wins, "won": bool(won),
                        "others": [{"name": n, "cpu": bool(c), "total": t, "won": bool(w)} for n, c, t, w in others]})
        return out
