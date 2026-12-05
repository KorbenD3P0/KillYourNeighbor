import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cpu
from engine import Game, IllegalAction, new_game, build_deck, decks_needed, redact
from settings import SUITS, HAND_SIZE, CARDS_PER_DECK


def rigged(hands, top, deck=None, effects=False, turn=0, seed=1):
    """A Game with exact hands and starting card, seat `turn` to move first."""
    deck = [list(c) for c in (deck if deck is not None else [["9", "Clubs"]] * 10)]
    g = Game([[list(c) for c in h] for h in hands], deck, list(top), effects, random.Random(seed))
    g.turn = turn
    if g.phase == "play":
        g._settle()
    return g


H = lambda f, s="Hearts": [f, s]


class Rules(unittest.TestCase):
    def test_deal_sizes(self):
        g = new_game(4, 1, rng=random.Random(3))
        self.assertTrue(all(len(h) == HAND_SIZE for h in g.hands))
        self.assertEqual(sum(len(h) for h in g.hands) + len(g.deck) + 1, len(build_deck(decks_needed(4))))

    def test_decks_added_for_big_tables(self):
        self.assertEqual(decks_needed(2), 1)
        self.assertEqual(decks_needed(8), 2)

    def test_match_suit_or_face(self):
        g = rigged([[H("5"), H("6", "Spades")], [H("9")]], H("7"))
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play", "index": 1})  # 6 of Spades on 7 of Hearts
        g.apply(0, {"type": "play", "index": 0})

    def test_wrong_turn_and_bad_actions(self):
        g = rigged([[H("5")], [H("6")]], H("7"))
        for seat, action in [(1, {"type": "draw"}), (0, "x"), (0, {"type": "nope"}),
                             (0, {"type": "play", "index": 9}), (0, {"type": "play", "index": True}),
                             (0, {"type": "play"}), (0, {"type": "suit", "suit": "Hearts"})]:
            with self.assertRaises(IllegalAction):
                g.apply(seat, action)

    def test_two_stacks_then_draw(self):
        g = rigged([[H("2"), H("9")], [H("2", "Spades"), H("3", "Spades")], [H("4", "Clubs"), H("5", "Clubs")]],
                   H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.pendingDraw, g.penaltyFace, g.turn), (2, "2", 1))
        g.apply(1, {"type": "play", "index": 0})          # stack -> 4 owed
        # seat 2 has no 2 -> forced to draw 4, then turn moves on
        self.assertEqual(len(g.hands[2]), 2 + 4)
        self.assertEqual([e["count"] for e in g.events if e["kind"] == "draw"][0], 4)
        self.assertEqual((g.pendingDraw, g.penaltyFace), (0, ""))

    def test_joker_stacks_by_adding(self):
        g = rigged([[["Joker", "none"], H("9")], [["Joker", "none"], H("3")], [H("4", "Clubs"), H("5", "Clubs")]],
                   H("8"))
        g.apply(0, {"type": "play", "index": 0})
        g.apply(1, {"type": "play", "index": 0})
        self.assertEqual(len(g.hands[2]), 2 + 10)       # seat 2 has no Joker: draws 5 + 5

    def test_four_skips(self):
        g = rigged([[H("4"), H("9")], [H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual(g.turn, 2)

    def test_king_reverses(self):
        g = rigged([[H("K"), H("9")], [H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.direction, g.turn), (-1, 2))

    def test_jack_two_step_turn(self):
        g = rigged([[H("J"), H("9")], [H("5", "Clubs"), H("6", "Clubs")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.turn), ("choose_suit", 0))
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play", "index": 0})      # must choose a suit first
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "suit", "suit": "Stars"})
        g.apply(0, {"type": "suit", "suit": "Clubs"})
        self.assertEqual((g.phase, g.currentSuit, g.turn), ("play", "Clubs", 1))

    def test_going_out_with_jack_skips_suit_choice(self):
        g = rigged([[H("J")], [H("5")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.winner), ("over", 0))

    def test_round_end(self):
        g = rigged([[H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.winner), ("over", 0))
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "draw"})

    def test_voluntary_draw_ends_turn(self):
        g = rigged([[H("5"), H("6")], [H("7")]], H("8"))
        g.apply(0, {"type": "draw"})
        self.assertEqual((len(g.hands[0]), g.turn), (3, 1))

    def test_no_legal_card_draws_automatically(self):
        g = rigged([[H("5")], [["7", "Spades"]]], H("8"), turn=1)
        self.assertEqual(len(g.hands[1]), 2)
        self.assertEqual(g.turn, 0)

    def test_reshuffle_when_deck_empty(self):
        g = rigged([[H("5"), H("6")], [H("7")]], H("8"), deck=[])
        g.pile = [H("A", "Clubs"), H("3", "Clubs"), H("8")]
        g.apply(0, {"type": "draw"})
        self.assertEqual(len(g.hands[0]), 3)
        self.assertEqual(g.pile, [H("8")])
        self.assertTrue(any(e["kind"] == "reshuffle" for e in g.events))

    def test_start_effects(self):
        g = Game([[H("2")], [H("2", "Spades")]], [H("9")] * 10, ["2", "Clubs"], True, random.Random(1))
        self.assertEqual((g.pendingDraw, g.penaltyFace), (2, "2"))      # someone can stack, so it stays owed
        g = Game([[H("5")], [H("6")]], [H("9")] * 10, ["2", "Clubs"], True, random.Random(1))
        first = [e for e in g.events if e["kind"] == "draw"][0]         # nobody can stack: first seat draws 2
        self.assertEqual((first["count"], first["forced"]), (2, True))
        g = Game([[["Joker", "none"]], [["Joker", "none"]]], [H("9")] * 10, ["Joker", "none"], True, random.Random(1))
        self.assertEqual((g.pendingDraw, g.penaltyFace), (5, "Joker"))
        g = Game([[H("5")]] * 3, [H("9")] * 10, ["K", "Clubs"], True, random.Random(1))
        self.assertEqual(g.direction, -1)
        g = Game([[H("5", "Spades"), H("6", "Spades")]] * 2, [H("9")] * 10, ["J", "Clubs"], True, random.Random(1))
        self.assertEqual(g.phase, "choose_suit")
        first = g.turn
        g.apply(first, {"type": "suit", "suit": "Spades"})
        self.assertEqual((g.phase, g.turn), ("play", first))   # the picker plays first
        g = Game([[H("5")]] * 3, [H("9")] * 10, ["2", "Clubs"], False, random.Random(1))
        self.assertEqual(g.pendingDraw, 0)

    def test_start_skip_four(self):
        for seed in range(5):
            g = Game([[H("5", "Clubs")]] * 3, [H("9")] * 10, ["4", "Clubs"], True, random.Random(seed))
            skipped = [e for e in g.events if e["kind"] == "start_skip"][0]["seat"]
            self.assertEqual(g.turn, (skipped + 1) % 3)

    def test_stalemate_ends_round(self):
        g = Game([[["7", "Spades"]], [["8", "Spades"]]], [], ["9", "Hearts"], False, random.Random(1))
        self.assertEqual(g.phase, "over")
        self.assertEqual(g.winner, 0)

    def test_two_humans_zero_cpus_is_just_two_seats(self):
        g = new_game(2, rng=random.Random(9))
        self.assertEqual(g.seatCount, 2)


class Privacy(unittest.TestCase):
    VIEW_KEYS = {"seat", "phase", "turn", "direction", "top", "currentSuit", "pendingDraw", "penaltyFace",
                 "handCounts", "deckCount", "winner", "hand", "legal", "legalSuits"}

    def test_view_contains_only_own_hand(self):
        g = rigged([[H("5")], [H("6")], [H("7")]], H("8"))
        v = g.view(1)
        self.assertEqual(v["hand"], [H("6")])
        self.assertEqual(v["handCounts"], [1, 1, 1])
        self.assertTrue(set(v) <= self.VIEW_KEYS)
        self.assertNotIn("hand", g.view(None))          # shared table screen: no hand at all
        self.assertTrue(set(g.view(None)) <= self.VIEW_KEYS)
        self.assertNotIn("deck", json.dumps(g.view(0)).lower().replace("deckcount", ""))

    def test_view_is_a_copy(self):
        g = rigged([[H("5")], [H("6")]], H("8"))
        g.view(0)["hand"].append(H("A"))
        g.view(0)["top"][0] = "Q"
        self.assertEqual(len(g.hands[0]), 1)
        self.assertEqual(g.pile[-1], H("8"))

    def test_only_the_drawer_sees_what_was_drawn(self):
        g = rigged([[H("5"), H("6")], [H("7")], [H("9")]], H("8"))
        g.apply(0, {"type": "draw"})
        draw = [e for e in g.events if e["kind"] == "draw"][-1]
        self.assertIn("cards", redact(draw, 0))
        self.assertNotIn("cards", redact(draw, 1))
        self.assertNotIn("cards", redact(draw, 2))
        self.assertNotIn("cards", redact(draw, None))
        self.assertEqual(redact(draw, 1)["count"], 1)   # the count is public
        for viewer in (1, 2, None):
            self.assertNotIn("cards", json.dumps(g.view_events(viewer)))

    def test_forced_draw_also_redacted(self):
        g = rigged([[H("5")], [["7", "Spades"]]], H("8"), turn=1)
        for viewer in (0, None):
            ev = [e for e in g.view_events(viewer) if e["kind"] == "draw"]
            self.assertTrue(ev and all("cards" not in e for e in ev))
        self.assertTrue(all("cards" in e for e in g.view_events(1) if e["kind"] == "draw"))

    def test_cpu_only_receives_a_view(self):
        g = rigged([[H("5", "Clubs"), H("6")], [H("7")]], H("8"))
        action = cpu.choose_action(g.view(0))
        self.assertEqual(action, {"type": "play", "index": 1})
        # the view carries no other seat's cards, so there is nothing else for a CPU to look at
        self.assertNotIn("7", json.dumps(g.view(0)["hand"]))

    def test_full_bot_games_finish_and_never_leak(self):
        for seed in range(60):
            rng = random.Random(seed)
            players = rng.choice([2, 3, 4])
            g = new_game(players, rng=rng, startEffects=rng.random() < 0.5)
            steps = 0
            while g.phase != "over":
                steps += 1
                self.assertLess(steps, 5000, "game did not finish")
                seat = g.turn
                for s in list(range(players)) + [None]:
                    v = g.view(s)
                    self.assertTrue(set(v) <= self.VIEW_KEYS)
                    if s is None:
                        self.assertNotIn("hand", v)
                    else:
                        self.assertEqual(v["hand"], g.hands[s])
                    for e in g.view_events(s):
                        if e["kind"] == "draw" and e["seat"] != s:
                            self.assertNotIn("cards", e)
                # a stale/other seat can never act
                other = (seat + 1) % players
                with self.assertRaises(IllegalAction):
                    g.apply(other, {"type": "draw"})
                g.apply(seat, cpu.choose_action(g.view(seat)))
            self.assertIsNotNone(g.winner)
            total = sum(len(h) for h in g.hands) + len(g.deck) + len(g.pile)
            self.assertEqual(total, len(build_deck(decks_needed(players))))


if __name__ == "__main__":
    unittest.main()


class SaveAndRestore(unittest.TestCase):
    """A game saved to JSON and restored must carry on exactly like the original, so a server can
    stop and start between two players' turns without changing the game."""

    def play_out(self, game, limit=600):
        for _ in range(limit):
            if game.phase == "over":
                break
            game.apply(game.turn, cpu.choose_action(game.view(game.turn)))
        return game

    def test_round_trip_at_every_step_matches_the_original(self):
        for seed in range(6):
            for seats in (2, 4, 6):
                a = new_game(seats, 1, True, random.Random(seed))
                steps = 0
                while a.phase != "over" and steps < 400:
                    blob = json.loads(json.dumps(a.to_dict()))      # through real JSON, as on disk
                    b = Game.from_dict(blob)
                    self.assertEqual(json.dumps(a.to_dict(), sort_keys=True), json.dumps(b.to_dict(), sort_keys=True))
                    action = cpu.choose_action(a.view(a.turn))
                    a.apply(a.turn, action)
                    b.apply(b.turn, action)
                    self.assertEqual(a.view(a.turn), b.view(b.turn))
                    steps += 1
                self.assertEqual(a.winner, b.winner)

    def test_restored_game_keeps_drawing_the_same_cards(self):
        # an empty-ish deck forces the pile to be reshuffled with the RNG: that state must survive too
        a = new_game(3, 1, False, random.Random(3))
        a.deck = a.deck[:3]
        b = Game.from_dict(json.loads(json.dumps(a.to_dict())))
        for _ in range(80):
            if a.phase == "over":
                break
            act = cpu.choose_action(a.view(a.turn))
            a.apply(a.turn, act)
            b.apply(b.turn, act)
            self.assertEqual(a.hands, b.hands)
            self.assertEqual(a.deck, b.deck)

    def test_damaged_saves_are_refused(self):
        good = new_game(2, 1, True, random.Random(1)).to_dict()
        for mutate in (lambda d: d.pop("hands"), lambda d: d.update(phase="nonsense"),
                       lambda d: d.update(turn=9), lambda d: d.update(pile=[]), lambda d: d.update(rng=[3, [1], None])):
            bad = json.loads(json.dumps(good))
            mutate(bad)
            with self.assertRaises((ValueError, KeyError, TypeError)):
                Game.from_dict(bad)

    def test_six_seats_deal_and_play(self):
        g = new_game(6, 1, True, random.Random(2))
        self.assertEqual([len(h) for h in g.hands], [HAND_SIZE] * 6)
        self.play_out(g)
        self.assertEqual(g.phase, "over")
