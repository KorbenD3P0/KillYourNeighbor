"""Achievements. Worked out from a profile's finished matches each time they are asked for, so nothing extra is stored:
they apply to matches played before they existed, and they disappear with the profile.

A match here is a dict: {ended, mode, rounds, won, wins (rounds this player won), players (seats at the table),
people (seats held by humans, this player included)}. Matches are given oldest first."""

# id, name, what it takes, goal
ACHIEVEMENTS = [
    ("first_match", "Pull up a chair", "Finish your first match.", 1),
    ("first_win", "First blood", "Win a match.", 1),
    ("matches_25", "Regular", "Finish 25 matches.", 25),
    ("wins_10", "Neighbor slayer", "Win 10 matches.", 10),
    ("streak_3", "Hat trick", "Win 3 matches in a row.", 3),
    ("sweep", "Clean sweep", "Win a match by winning every round.", 1),
    ("first_round", "Round one", "Win a round.", 1),
    ("rounds_25", "Round after round", "Win 25 rounds.", 25),
    ("full_table", "Full table", "Finish a match with 4 or more players.", 1),
    ("friends", "Better with friends", "Finish a match with at least 2 other people.", 1),
    ("slow_win", "Worth the wait", "Win a take-your-time match.", 1),
]


def compute(matches, round_wins=None):
    """[{id, name, text, goal, progress, done, earned}] in a fixed order. `earned` is the end time of the match that
    completed it (None while unfinished). `progress` never exceeds `goal`.
    `round_wins` is the end time of every round the player won, oldest first, counted round by round so it includes
    rounds of matches still being played. Without it the round wins are added up from the finished matches."""
    state = {a[0]: {"progress": 0, "earned": None} for a in ACHIEVEMENTS}
    goals = {a[0]: a[3] for a in ACHIEVEMENTS}
    played = won = streak = best_streak = 0
    from_matches = [m["ended"] for m in matches for _ in range(m["wins"])]
    if round_wins is None:
        round_wins = from_matches
    elif len(round_wins) < len(from_matches):
        # matches saved before rounds were recorded one by one still count: fill in from the oldest of them
        round_wins = from_matches[:len(from_matches) - len(round_wins)] + list(round_wins)

    def set_progress(key, value, when):
        s = state[key]
        if s["earned"] is not None:
            return
        s["progress"] = min(value, goals[key])
        if s["progress"] >= goals[key]:
            s["earned"] = when

    def once(key, condition, when):
        if condition:
            set_progress(key, 1, when)

    for m in matches:
        when = m["ended"]
        played += 1
        if m["won"]:
            won += 1
            streak += 1
            best_streak = max(best_streak, streak)
        else:
            streak = 0
        set_progress("first_match", played, when)
        set_progress("matches_25", played, when)
        set_progress("first_win", won, when)
        set_progress("wins_10", won, when)
        set_progress("streak_3", best_streak, when)
        once("sweep", m["won"] and m["rounds"] >= 2 and m["wins"] >= m["rounds"], when)
        once("full_table", m["players"] >= 4, when)
        once("friends", m["people"] >= 3, when)
        once("slow_win", m["won"] and m["mode"] == "slow", when)

    for key in ("first_round", "rounds_25"):
        goal = goals[key]
        set_progress(key, len(round_wins), round_wins[goal - 1] if len(round_wins) >= goal else None)
    return [{"id": key, "name": name, "text": text, "goal": goal, "progress": state[key]["progress"],
             "done": state[key]["earned"] is not None, "earned": state[key]["earned"]}
            for key, name, text, goal in ACHIEVEMENTS]
