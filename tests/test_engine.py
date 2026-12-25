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
        # seat 2 has no 2: nothing happens by itself, they must press draw (4 owed), then the turn moves on
        self.assertEqual(len(g.hands[2]), 2)
        g.apply(2, {"type": "draw"})
        self.assertEqual(len(g.hands[2]), 2 + 4)
        self.assertEqual([e["count"] for e in g.events if e["kind"] == "draw"][0], 4)
        self.assertEqual((g.pendingDraw, g.penaltyFace), (0, ""))

    def test_joker_stacks_by_adding(self):
        g = rigged([[["Joker", "none"], H("9")], [["Joker", "none"], H("3")], [H("4", "Clubs"), H("5", "Clubs")]],
                   H("8"))
        g.apply(0, {"type": "play", "index": 0})
        g.apply(1, {"type": "play", "index": 0})
        g.apply(2, {"type": "draw"})
        self.assertEqual(len(g.hands[2]), 2 + 10)       # seat 2 has no Joker: draws 5 + 5

    def test_face_match_still_works_under_jokers(self):
        # last legal card is the 8 of Hearts; the Jokers on top must not hide its face
        for jokers in (1, 2):
            hands = [[["Joker", "none"]] * jokers + [H("9")], [["Joker", "none"]] * jokers + [H("3")],
                     [H("8", "Spades"), H("5", "Clubs"), H("6", "Clubs")]]
            g = rigged(hands, H("8"))
            g.apply(0, {"type": "play", "index": 0})
            if jokers == 2:
                g.apply(1, {"type": "play", "index": 0})
            g.apply(2 if jokers == 2 else 1, {"type": "draw"})   # settle the penalty
            self.assertEqual((g.currentFace, g.currentSuit), ("8", "Hearts"))
            g.turn = 2
            g.penaltyFace, g.pendingDraw = "", 0
            self.assertIn(0, g.view(2)["legal"])             # 8 of Spades: same face, different suit
            self.assertNotIn(1, g.view(2)["legal"])          # 5 of Clubs matches nothing
            g.apply(2, {"type": "play", "index": 0})
            self.assertEqual((g.currentFace, g.currentSuit), ("8", "Spades"))

    def test_old_saved_game_gets_face_from_pile(self):
        g = rigged([[H("9")], [H("3")]], H("8"))
        g.pile.append(["Joker", "none"])
        d = g.to_dict()
        del d["currentFace"]
        self.assertEqual(Game.from_dict(d).currentFace, "8")

    def test_four_skips(self):
        g = rigged([[H("4"), H("9")], [H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual(g.turn, 2)

    def test_king_reverses(self):
        g = rigged([[H("K"), H("9")], [H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.direction, g.turn), (-1, 2))

    def test_king_skips_the_other_player_at_a_two_player_table(self):
        g = rigged([[H("K"), H("9")], [H("5")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.direction, g.turn), (1, 0))             # the King's player goes again
        self.assertEqual([e["kind"] for e in g.events if e["kind"] in ("skip", "reverse")], ["skip"])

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

    def test_going_out_on_a_joker_waits_for_the_penalty_to_settle(self):
        J = ["Joker", "none"]
        g = rigged([[J], [J, H("3")]], H("8"), deck=[H("9", "Clubs")] * 20)
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.turn, g.pendingDraw, len(g.hands[0])), ("play", 1, 5, 0))
        self.assertTrue(any(e["kind"] == "out_pending" for e in g.events))
        self.assertEqual(g.view(1)["legal"], [0])                    # seat 1 can stack its own Joker
        g.apply(1, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.turn, g.pendingDraw), ("play", 0, 10))
        self.assertEqual(g.view(0)["legal"], [])                     # seat 0 has nothing to stack with
        g.apply(0, {"type": "draw"})                                 # back in the game with 10 cards
        self.assertEqual((g.phase, len(g.hands[0]), g.turn, g.pendingDraw), ("play", 10, 1, 0))
        self.assertIsNone(g.winner)

    def test_going_out_on_a_two_wins_when_nobody_stacks_it(self):
        g = rigged([[H("2")], [H("4"), H("5")]], H("8"), deck=[H("9", "Clubs")] * 20)
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.pendingDraw), ("play", 2))
        g.apply(1, {"type": "draw"})                                 # seat 1 has no 2 and takes the penalty
        self.assertEqual((g.phase, g.winner, len(g.hands[1])), ("over", 0, 4))
        self.assertEqual(g.events[-1]["kind"], "round_over")

    def test_a_stack_can_go_round_a_bigger_table_and_back(self):
        g = rigged([[H("2")], [H("2", "Spades"), H("9")], [H("2", "Clubs"), H("9", "Clubs")]], H("8"),
                   deck=[H("9", "Clubs")] * 20)
        g.apply(0, {"type": "play", "index": 0})
        g.apply(1, {"type": "play", "index": 0})
        g.apply(2, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.turn, g.pendingDraw), ("play", 0, 6))
        g.apply(0, {"type": "draw"})
        self.assertEqual((g.phase, len(g.hands[0]), g.turn), ("play", 6, 1))

    def test_two_seats_out_on_one_stack_the_first_to_go_out_wins(self):
        g = rigged([[H("2")], [H("2", "Spades")], [H("5"), H("6")]], H("8"), deck=[H("9", "Clubs")] * 20)
        g.apply(0, {"type": "play", "index": 0})
        g.apply(1, {"type": "play", "index": 0})
        g.apply(2, {"type": "draw"})                                 # 4 cards to seat 2; seats 0 and 1 are both empty
        self.assertEqual((g.phase, g.winner), ("over", 0))

    def test_going_out_on_an_ordinary_card_still_ends_at_once(self):
        g = rigged([[H("5")], [H("6")]], H("8"))
        g.apply(0, {"type": "play", "index": 0})
        self.assertEqual((g.phase, g.winner), ("over", 0))

    def test_the_pending_out_seat_survives_a_save(self):
        J = ["Joker", "none"]
        g = rigged([[J], [H("3"), H("4")]], H("8"), deck=[H("9", "Clubs")] * 20)
        g.apply(0, {"type": "play", "index": 0})
        h = Game.from_dict(json.loads(json.dumps(g.to_dict())))
        h.apply(1, {"type": "draw"})
        self.assertEqual((h.phase, h.winner), ("over", 0))

    def test_voluntary_draw_ends_turn(self):
        g = rigged([[H("5"), H("6")], [H("7")]], H("8"))
        g.apply(0, {"type": "draw"})
        self.assertEqual((len(g.hands[0]), g.turn), (3, 1))

    def test_no_legal_card_never_draws_automatically(self):
        # an automatic draw would tell the table the player had nothing playable, so the player has to ask
        g = rigged([[H("5")], [["7", "Spades"]]], H("8"), turn=1)
        self.assertEqual(len(g.hands[1]), 1)
        self.assertEqual(g.turn, 1)
        self.assertEqual(g.view(1)["legal"], [])
        self.assertEqual([e for e in g.events if e["kind"] == "draw"], [])
        g.apply(1, {"type": "draw"})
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
        self.assertEqual((g.pendingDraw, g.turn), (2, g.turn))          # nobody can stack: first seat must press draw
        g.apply(g.turn, {"type": "draw"})
        first = [e for e in g.events if e["kind"] == "draw"][0]
        self.assertEqual(first["count"], 2)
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
        g.apply(0, {"type": "draw"})                  # nobody can play and the deck is empty: each seat draws nothing
        self.assertEqual(g.phase, "play")
        g.apply(1, {"type": "draw"})
        self.assertEqual(g.phase, "over")
        self.assertEqual(g.winner, 0)

    def test_two_humans_zero_cpus_is_just_two_seats(self):
        g = new_game(2, rng=random.Random(9))
        self.assertEqual(g.seatCount, 2)


class Privacy(unittest.TestCase):
    VIEW_KEYS = {"seat", "phase", "turn", "direction", "top", "currentSuit", "currentFace", "pendingDraw", "penaltyFace",
                 "handCounts", "deckCount", "winner", "hand", "legal", "legalSuits", "calledOut", "knocked"}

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
        g.apply(1, {"type": "draw"})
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


def knock_game():
    """3 seats. Seat 0 plays 5H and is left with 1 card; seats 1 and 2 have plenty of Hearts to play."""
    g = rigged([[H("5"), H("6")], [H("9"), H("3"), H("4", "Clubs")], [H("8"), H("2", "Clubs"), H("10")]], H("7"))
    g.apply(0, {"type": "play", "index": 0})
    return g


class Knocking(unittest.TestCase):
    def test_knocking_in_time_leaves_nothing_to_call_out(self):
        g = knock_game()
        g.knock(0)
        g.apply(1, {"type": "play", "index": 0})
        self.assertEqual(g.caught, [])
        g.callout(2, 0)
        self.assertEqual(g.drawOnly, [])
        self.assertEqual(g.badCalls[2], 1)       # a false alarm, but the first one is free
        self.assertEqual(len(g.hands[2]), 3)

    def test_forgetting_then_being_called_out_forces_a_draw_next_turn(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})          # next player acts: the knock deadline passes
        self.assertEqual(g.caught, [0])
        g.apply(2, {"type": "play", "index": 0})
        events = g.callout(1, 0)                           # seat 0 may not have played yet: it is their turn
        self.assertEqual([e["kind"] for e in events][:1], ["callout"])
        self.assertTrue(events[0]["ok"])
        self.assertEqual(g.badCalls[1], 0)                 # the caller is not penalised
        self.assertEqual(g.turn, 0)                        # still their turn: they must press draw themselves
        g.apply(0, {"type": "draw"})
        self.assertEqual(len(g.hands[0]), 2)
        self.assertEqual(g.turn, 1)
        self.assertEqual(g.drawOnly, [])

    def test_view_shows_who_has_knocked(self):
        g = knock_game()
        self.assertEqual(g.view(1)["knocked"], [])
        g.knock(0)
        self.assertEqual(g.view(1)["knocked"], [0])
        self.assertEqual(g.view(None)["knocked"], [0])
        g.apply(1, {"type": "play", "index": 0})
        g.apply(2, {"type": "play", "index": 0})
        g.callout(1, 0)                                    # nothing to call out; seat 0 knocked
        g.apply(0, {"type": "draw"})                       # back to 2 cards: no longer shown
        self.assertEqual(g.view(1)["knocked"], [])

    def test_call_out_before_next_player_acts_is_valid(self):
        g = knock_game()                                   # seat 0 is at 1 card and has not knocked
        events = g.callout(1, 0)                           # seat 1 has not acted yet
        self.assertTrue(events[0]["ok"])
        self.assertEqual(g.badCalls[1], 0)
        self.assertEqual(g.drawOnly, [0])
        g2 = knock_game()
        g2.knock(0)
        g2.callout(1, 0)                                   # knocked in time: still a false alarm
        self.assertEqual(g2.drawOnly, [])
        self.assertEqual(g2.badCalls[1], 1)

    def test_called_out_player_cannot_play_card_and_view_has_no_legal_moves(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        g.callout(2, 0)                                    # called while it is seat 2's turn
        self.assertEqual(g.drawOnly, [0])
        self.assertEqual(g.view(None)["calledOut"], [0])
        g.apply(2, {"type": "play", "index": 0})
        # seat 0's turn: they can only draw (by pressing draw), never play
        self.assertEqual(g.view(0)["legal"], [])
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play", "index": 0})
        g.apply(0, {"type": "draw"})
        self.assertEqual(len(g.hands[0]), 2)
        self.assertEqual(g.drawOnly, [])

    def test_call_out_window_closes_when_the_offender_acts(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        g.apply(2, {"type": "play", "index": 0})
        g.apply(0, {"type": "play", "index": 0})            # seat 0 wins with its last card; round over
        self.assertEqual(g.phase, "over")
        with self.assertRaises(IllegalAction):
            g.callout(1, 0)

    def test_offender_who_plays_before_being_called_out_is_safe(self):
        g = rigged([[H("5"), H("6"), H("2", "Spades")], [H("9"), H("3"), H("4", "Clubs")], [H("8"), H("10"), H("Q")]],
                   H("7"))
        g.apply(0, {"type": "play", "index": 0})
        g.apply(0 + 1, {"type": "play", "index": 0})
        self.assertEqual(g.caught, [])                      # seat 0 still holds 2 cards, nothing was owed

    def test_late_knock_does_not_undo_a_miss(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        events = g.knock(0)
        self.assertTrue(events[0]["late"])
        self.assertEqual(g.caught, [0])
        g.callout(2, 0)
        self.assertEqual(g.drawOnly, [0])

    def test_simultaneous_call_outs_do_not_punish_the_second_caller(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        g.callout(2, 0)
        g.callout(1, 0)
        g.callout(1, 0)
        self.assertEqual(g.badCalls, [0, 0, 0])

    def test_false_calls_and_early_knocks_are_free_once_then_cost_a_card(self):
        g = rigged([[H("5"), H("6"), H("2", "Spades")], [H("9"), H("3")], [H("8"), H("10")]], H("7"),
                   deck=[H("A", "Clubs")] * 6)
        g.knock(0)                                          # 3 cards: free
        self.assertEqual(len(g.hands[0]), 3)
        g.knock(0)                                          # second time: a penalty card
        self.assertEqual(len(g.hands[0]), 4)
        g.callout(1, 2)
        self.assertEqual(len(g.hands[1]), 2)
        events = g.callout(1, 2)
        self.assertEqual(len(g.hands[1]), 3)
        self.assertEqual(events[-1]["kind"], "draw")
        self.assertEqual(events[-1]["reason"], "false_callout")
        # nobody else can see the drawn card
        self.assertNotIn("cards", redact(events[-1], 0))
        self.assertIn("cards", redact(events[-1], 1))

    def test_wrong_knocks_and_call_outs_say_whether_they_were_free(self):
        g = rigged([[H("5"), H("6"), H("2", "Spades")], [H("9"), H("3")], [H("8"), H("10")]], H("7"),
                   deck=[H("A", "Clubs")] * 6)
        first, second = g.knock(0), g.knock(0)
        self.assertEqual((first[0]["bad"], first[0]["free"]), (True, True))
        self.assertEqual((second[0]["bad"], second[0]["free"]), (True, False))
        self.assertEqual(second[-1]["reason"], "false_knock")
        calls = [g.callout(1, 2)[0], g.callout(1, 2)[0]]
        self.assertEqual([c["free"] for c in calls], [True, False])

    def test_bad_targets_are_refused(self):
        g = knock_game()
        for bad in (0, 9, -1, "1", None, True):
            with self.assertRaises(IllegalAction):
                g.callout(0, bad)
        with self.assertRaises(IllegalAction):
            g.knock(7)

    def test_drawing_counts_as_the_next_players_action(self):
        g = rigged([[H("5"), H("6")], [H("K", "Clubs"), H("3", "Clubs")], [H("8"), H("10")]], H("7"),
                   deck=[H("A", "Clubs")] * 6)
        g.apply(0, {"type": "play", "index": 0})
        g.apply(1, {"type": "draw"})         # seat 1 had nothing playable and drew: that draw is the next action
        self.assertEqual(g.caught, [0])

    def test_view_gives_no_hint_who_is_caught(self):
        g = knock_game()
        before = json.dumps(g.view(2), sort_keys=True)
        g.apply(1, {"type": "play", "index": 0})
        after = g.view(2)
        self.assertEqual(after["calledOut"], [])
        self.assertNotIn("caught", json.dumps(after).lower())

    def test_a_player_can_be_caught_and_called_out_every_time_they_reach_one_card(self):
        g = knock_game()
        for lap in range(3):
            self.assertEqual(len(g.hands[0]), 1)
            seat = g.turn
            g.apply(seat, {"type": "draw"})                # the next player acts without seat 0 having knocked
            self.assertEqual(g.caught, [0], lap)
            g.callout(1 if seat != 1 else 2, 0)            # called out: its next turn is draw-only
            self.assertEqual(g.drawOnly, [0], lap)
            while len(g.hands[0]) == 1:
                g.apply(g.turn, {"type": "draw"})          # the turn reaches seat 0, which has to draw
            self.assertEqual((len(g.hands[0]), g.drawOnly), (2, []), lap)
            while g.turn != 0:
                g.apply(g.turn, {"type": "draw"})
            g.hands[0] = [[("6"), g.currentSuit], H("9")]  # something playable and a spare, then down to 1 card again
            g.pendingDraw, g.drawOnly = 0, []
            g.apply(0, {"type": "play", "index": 0})

    def test_forced_penalty_draw_resets_knock_tracking(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        g.hands[0].append(H("9"))
        g._resync(0)
        self.assertEqual(g.caught, [])

    def test_saves_keep_the_knock_state_and_old_saves_still_load(self):
        g = knock_game()
        g.apply(1, {"type": "play", "index": 0})
        h = Game.from_dict(json.loads(json.dumps(g.to_dict())))
        self.assertEqual(h.caught, [0])
        h.callout(2, 0)
        self.assertEqual(h.drawOnly, [0])
        old = g.to_dict()
        for key in ("knocked", "watch", "caught", "drawOnly", "badKnocks", "badCalls"):
            del old[key]
        self.assertEqual(Game.from_dict(old).caught, [])
        bad = g.to_dict()
        bad["caught"] = [99]
        with self.assertRaises(ValueError):
            Game.from_dict(bad)

    def test_random_bot_games_with_random_table_calls_stay_consistent(self):
        for seed in range(40):
            rng = random.Random(seed)
            g = new_game(rng.randint(2, 6), 1, rng=rng)
            for _ in range(600):
                if g.phase == "over":
                    break
                seat = g.turn
                g.apply(seat, cpu.choose_action(g.view(seat)))
                for _ in range(rng.randint(0, 2)):
                    who = rng.randrange(g.seatCount)
                    try:
                        if rng.random() < 0.5:
                            g.knock(who)
                        else:
                            g.callout(who, rng.randrange(g.seatCount))
                    except IllegalAction:
                        pass
                for s in g.caught + g.drawOnly:
                    self.assertTrue(0 <= s < g.seatCount)
                total = sum(len(h) for h in g.hands) + len(g.deck) + len(g.pile)
                self.assertEqual(total, len(build_deck(decks_needed(g.seatCount))))


class SkippedAfterKnocking(unittest.TestCase):
    def skip_seat_0(self, knock):
        g = knock_game()                                   # seat 0 is at 1 card
        if knock:
            g.knock(0)
        g.apply(1, {"type": "play", "index": 0})
        g.hands[2].append(["4", g.currentSuit])
        g.apply(2, {"type": "play", "index": len(g.hands[2]) - 1})
        self.assertEqual(g.turn, 1)
        return g

    def test_the_next_turn_is_draw_only(self):
        g = self.skip_seat_0(knock=True)
        self.assertEqual(g.drawOnly, [0])
        self.assertIn("skip_draw", [e["kind"] for e in g.events])
        g.apply(1, {"type": "draw"})
        g.apply(2, {"type": "draw"})
        g.hands[0] = [["9", g.currentSuit]]                # playable, but not allowed
        self.assertEqual(g.view(0)["legal"], [])
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play", "index": 0})
        g.apply(0, {"type": "draw"})
        self.assertEqual((len(g.hands[0]), g.drawOnly), (2, []))

    def test_without_a_knock_it_is_left_to_the_call_out(self):
        g = self.skip_seat_0(knock=False)
        self.assertEqual(g.drawOnly, [])
        g.callout(1, 0)
        self.assertEqual(g.drawOnly, [0])

    def test_a_king_at_a_two_seat_table_counts(self):
        g = rigged([[H("5"), H("6")], [H("K"), H("3"), H("4")]], H("7"))
        g.apply(0, {"type": "play", "index": 0})
        g.knock(0)
        g.apply(1, {"type": "play", "index": 0})
        self.assertEqual((g.turn, g.drawOnly), (1, [0]))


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
