"""Circles: small groups of profiles (friends, family, a house) with a shared leaderboard.

A circle has a name, a short join code that its members share, and an owner. Anyone with the code can join (up to
MEMBER_MAX). The leaderboard counts only matches where at least two of the circle's members sat at the same table, so
it measures how people do against each other, not how much anyone plays alone against CPUs. Members can see each
other's display names and those stats, and nothing else about each other. Leaving is always allowed; if the owner
leaves, the longest-standing member takes over, and a circle with no one left is deleted.
"""
import secrets

from profiles import ProfileError, ID_ALPHABET

CODE_LENGTH = 6
NAME_MAX = 24
MEMBER_MAX = 30
CIRCLES_PER_PROFILE = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS circles (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, owner TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS circle_members (
    circle_id INTEGER NOT NULL REFERENCES circles(id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE, joined REAL NOT NULL,
    PRIMARY KEY (circle_id, profile_id));
CREATE INDEX IF NOT EXISTS circle_members_profile ON circle_members(profile_id);
"""


def clean_circle_name(raw):
    if not isinstance(raw, str):
        raise ProfileError("Enter a name for the circle.")
    name = " ".join("".join(ch for ch in raw if ch.isprintable()).split())[:NAME_MAX].strip()
    if not name:
        raise ProfileError("Enter a name for the circle.")
    return name


def clean_join_code(raw):
    return "".join(str(raw or "").split()).upper() if isinstance(raw, str) else ""


class Circles:
    def __init__(self, profiles):
        self.p = profiles
        self.db = profiles.db
        self.db.executescript(SCHEMA)
        profiles.before_delete.append(self.leave_all)

    # ------------------------------------------------------------ membership

    def _circle(self, cid):
        row = self.db.execute("SELECT id, code, name, owner FROM circles WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise ProfileError("That circle no longer exists.")
        return row

    def _need_member(self, cid, pid):
        row = self._circle(cid)
        if self.db.execute("SELECT 1 FROM circle_members WHERE circle_id = ? AND profile_id = ?", (cid, pid)).fetchone() is None:
            raise ProfileError("You are not in that circle.")
        return row

    def _count(self, pid):
        return self.db.execute("SELECT COUNT(*) FROM circle_members WHERE profile_id = ?", (pid,)).fetchone()[0]

    def create(self, pid, name):
        name = clean_circle_name(name)
        if self._count(pid) >= CIRCLES_PER_PROFILE:
            raise ProfileError("You are in as many circles as allowed. Leave one first.")
        for _ in range(20):
            code = "".join(secrets.choice(ID_ALPHABET) for _ in range(CODE_LENGTH))
            if self.db.execute("SELECT 1 FROM circles WHERE code = ?", (code,)).fetchone() is None:
                break
        else:
            raise ProfileError("Could not make a circle. Try again.")
        now = self.p.now()
        with self.db:
            cur = self.db.execute("INSERT INTO circles (code, name, owner, created) VALUES (?,?,?,?)", (code, name, pid, now))
            self.db.execute("INSERT INTO circle_members (circle_id, profile_id, joined) VALUES (?,?,?)", (cur.lastrowid, pid, now))
        return cur.lastrowid

    def join(self, pid, code):
        """Join by code. An unknown code and a full circle both raise ProfileError (the caller counts misses)."""
        row = self.db.execute("SELECT id FROM circles WHERE code = ?", (clean_join_code(code),)).fetchone()
        if row is None:
            raise ProfileError("No circle has that code. Check it and try again.")
        cid = row[0]
        if self.db.execute("SELECT 1 FROM circle_members WHERE circle_id = ? AND profile_id = ?", (cid, pid)).fetchone():
            return cid                                   # already in: joining again is harmless
        if self._count(pid) >= CIRCLES_PER_PROFILE:
            raise ProfileError("You are in as many circles as allowed. Leave one first.")
        n = self.db.execute("SELECT COUNT(*) FROM circle_members WHERE circle_id = ?", (cid,)).fetchone()[0]
        if n >= MEMBER_MAX:
            raise ProfileError("That circle is full.")
        with self.db:
            self.db.execute("INSERT INTO circle_members (circle_id, profile_id, joined) VALUES (?,?,?)", (cid, pid, self.p.now()))
        return cid

    def leave(self, pid, cid):
        """Leave a circle. The owner leaving hands the circle to the longest-standing member; the last one out deletes it."""
        _, _, _, owner = self._need_member(cid, pid)
        with self.db:
            self.db.execute("DELETE FROM circle_members WHERE circle_id = ? AND profile_id = ?", (cid, pid))
            heir = self.db.execute("SELECT profile_id FROM circle_members WHERE circle_id = ? ORDER BY joined, profile_id LIMIT 1", (cid,)).fetchone()
            if heir is None:
                self.db.execute("DELETE FROM circles WHERE id = ?", (cid,))
            elif owner == pid:
                self.db.execute("UPDATE circles SET owner = ? WHERE id = ?", (heir[0], cid))

    def leave_all(self, pid):
        for (cid,) in self.db.execute("SELECT circle_id FROM circle_members WHERE profile_id = ?", (pid,)).fetchall():
            self.leave(pid, cid)

    def remove(self, owner, cid, member):
        """The owner removes someone else."""
        _, _, _, current = self._need_member(cid, owner)
        if current != owner:
            raise ProfileError("Only the circle's owner can remove people.")
        if member == owner:
            raise ProfileError("Use Leave to leave your own circle.")
        if self.db.execute("DELETE FROM circle_members WHERE circle_id = ? AND profile_id = ?", (cid, member)).rowcount == 0:
            raise ProfileError("That person is not in the circle.")
        self.db.commit()

    def rename(self, owner, cid, name):
        _, _, _, current = self._need_member(cid, owner)
        if current != owner:
            raise ProfileError("Only the circle's owner can rename it.")
        with self.db:
            self.db.execute("UPDATE circles SET name = ? WHERE id = ?", (clean_circle_name(name), cid))

    # ------------------------------------------------------------ reading

    def mine(self, pid):
        """The circles this profile is in: [{id, name, code, owner (bool), members}], most recently joined first."""
        rows = self.db.execute(
            "SELECT c.id, c.name, c.code, c.owner, (SELECT COUNT(*) FROM circle_members m2 WHERE m2.circle_id = c.id) "
            "FROM circles c JOIN circle_members m ON m.circle_id = c.id WHERE m.profile_id = ? ORDER BY m.joined DESC, c.id DESC",
            (pid,)).fetchall()
        return [{"id": i, "name": n, "code": code, "owner": o == pid, "members": k} for i, n, code, o, k in rows]

    def board(self, pid, cid):
        """One circle and its leaderboard, for a member. Only matches with 2+ members at the table count."""
        _, code, name, owner = self._need_member(cid, pid)
        members = self.db.execute(
            "SELECT p.id, p.name FROM circle_members m JOIN profiles p ON p.id = m.profile_id WHERE m.circle_id = ? ORDER BY m.joined, p.id",
            (cid,)).fetchall()
        rows = self.db.execute(
            "SELECT gp.profile_id, COUNT(*), SUM(gp.won), SUM(gp.wins), MIN(CASE WHEN gp.won = 1 THEN gp.total END) "
            "FROM game_players gp WHERE gp.profile_id IN (SELECT profile_id FROM circle_members WHERE circle_id = ?) "
            "AND gp.game_id IN (SELECT gp2.game_id FROM game_players gp2 JOIN circle_members cm ON cm.profile_id = gp2.profile_id "
            "WHERE cm.circle_id = ? GROUP BY gp2.game_id HAVING COUNT(*) >= 2) GROUP BY gp.profile_id", (cid, cid)).fetchall()
        stats = {r[0]: r for r in rows}
        # rounds are counted as they finish, so the board moves before any match ends; like matches, only rounds with 2+
        # members at the table count
        round_rows = self.db.execute(
            "SELECT rp.profile_id, SUM(rp.won) FROM round_players rp "
            "WHERE rp.profile_id IN (SELECT profile_id FROM circle_members WHERE circle_id = ?) "
            "AND EXISTS (SELECT 1 FROM round_players r2 JOIN circle_members cm ON cm.profile_id = r2.profile_id "
            "WHERE cm.circle_id = ? AND r2.code = rp.code AND r2.match = rp.match AND r2.round = rp.round "
            "AND r2.seat != rp.seat) GROUP BY rp.profile_id", (cid, cid)).fetchall()
        round_wins = dict(round_rows)
        board = []
        for mid, mname in members:
            _, games, won, rounds, best = stats.get(mid, (mid, 0, 0, 0, None))
            rounds = max(rounds or 0, round_wins.get(mid) or 0)
            board.append({"id": mid, "name": mname, "you": mid == pid, "owner": mid == owner, "games": games, "won": won or 0,
                          "lost": games - (won or 0), "roundsWon": rounds or 0, "bestWinningScore": best})
        # most match wins first, then most round wins; with those equal the better record (fewer games), then the name,
        # so the order is stable
        board.sort(key=lambda r: (-r["won"], -r["roundsWon"], r["games"], r["name"].lower(), r["id"]))
        key = lambda r: (r["won"], r["roundsWon"], r["games"])
        for i, r in enumerate(board):
            tie = i > 0 and key(r) == key(board[i - 1])
            r["rank"] = board[i - 1]["rank"] if tie else i + 1
        return {"id": cid, "name": name, "code": code, "owner": owner == pid, "board": board}
