"""Kill Your Neighbor rules engine.

Pure game logic: no input(), no print(), no knowledge of who or what is sitting in a seat.
A seat is just a number (0, 1, 2, ...). Whoever drives the game (the terminal client, an online
server, a CPU) asks the engine for a *view* of the table from one seat, picks an action, and calls
apply(seat, action).

Privacy rule: the only things that leave this module are
  * view(seat)          - that seat's own hand plus public facts (never another hand, never the draw pile)
  * view_events(seat)   - events with other seats' drawn cards removed
Everything that reaches a player or a CPU should go through those two functions.

Actions:
    {"type": "play", "index": i}      play the card at position i of your own hand
    {"type": "draw"}                  draw (the owed penalty cards if any, otherwise 1) and end the turn
    {"type": "suit", "suit": "Hearts"}  choose the suit after playing a Jack (or a starting Jack)

Table calls, which are NOT turn-bound (any seat may make them at any moment of a round):
    knock(seat)                 knock on the table. Required when a play leaves you with 1 card
    callout(caller, target)     accuse `target` of not knocking at 1 card

The knock rule: play down to 1 card and you must knock before the next player acts (plays or draws).
Miss that and you are "caught" until you act again. A call-out against a caught seat (or against a seat
sitting on 1 card that has not knocked yet, even before the next player has acted) makes that seat's
next turn draw-only. Nothing in view() says who is caught: noticing is the players' job.
Being skipped (a 4, or a King at a two-seat table) while sitting on 1 card after knocking also makes that seat's
next turn draw-only. A skipped seat that has not knocked is left to the call-out rule.
A knock with more than 1 card, or a call-out of someone who is not caught, is free the first time in a
round and costs the offender a penalty card each time after that.
"""
import random

from settings import SUITS, FACES, HAND_SIZE, CARDS_PER_DECK, scoreHand


class IllegalAction(ValueError):
    """Raised when a seat tries something the rules (or the turn order) don't allow."""


# ---------------------------------------------------------------- card rules

def isLegal(card, currentFace, currentSuit, penaltyFace):
    # currentFace/currentSuit are those of the last non-Joker card played; Jokers don't change them
    if currentSuit == "none":
        # a game that starts on a Joker has no suit in play
        return True
    if card[0] == "J" or card[0] == "Joker":
        return True
    if card[1] == currentSuit or card[0] == currentFace:
        return True
    return False


def canPlay(card, currentFace, currentSuit, penaltyFace):
    if penaltyFace != "":
        return card[0] == penaltyFace  # under a penalty only a matching 2 or Joker may be played
    return isLegal(card, currentFace, currentSuit, penaltyFace)


def hasLegalCard(hand, currentFace, currentSuit, penaltyFace):
    for card in hand:
        if canPlay(card, currentFace, currentSuit, penaltyFace):
            return True
    return False


def cardText(card):
    if card[0] == "Joker":
        return "Joker"
    return card[0] + " of " + card[1]


# ------------------------------------------------------------- deck and deal

def decks_needed(playerCount, chosen=1):
    """Smallest number of decks (at least `chosen`) that covers every hand plus the starting card."""
    cardsNeeded = playerCount * HAND_SIZE + 1
    decks = max(1, chosen)
    while decks * CARDS_PER_DECK < cardsNeeded:
        decks += 1
    return decks


def build_deck(numDecks):
    deck = []
    for d in range(numDecks):
        for suit in SUITS:
            for face in FACES:
                deck.append([face, suit])
        deck.append(["Joker", "none"])
        deck.append(["Joker", "none"])
    return deck


def new_game(playerCount, numDecks=None, startEffects=True, rng=None):
    """Build a shuffled, dealt Game for `playerCount` seats."""
    rng = rng or random.Random()
    numDecks = decks_needed(playerCount, numDecks or 1)
    deck = build_deck(numDecks)
    hands = [[] for _ in range(playerCount)]
    for _ in range(HAND_SIZE):
        for hand in hands:
            hand.append(deck.pop(rng.randrange(len(deck))))
    startingCard = deck.pop(rng.randrange(len(deck)))
    return Game(hands, deck, startingCard, startEffects, rng)


# --------------------------------------------------------------------- events

def redact(event, viewer):
    """Copy of an event as `viewer` (a seat number, or None for the shared table) may see it."""
    out = dict(event)
    if out.get("cards") is not None:
        if viewer is not None and viewer == out["seat"]:
            out["cards"] = [list(c) for c in out["cards"]]
        else:
            del out["cards"]
    if out.get("card") is not None:
        out["card"] = list(out["card"])
    return out


def describe_event(event, name, viewer=None, fmt=cardText):
    """One line of narration for an event. `name(seat)` gives a seat's display name."""
    kind = event["kind"]
    who = name(event["seat"]) if event.get("seat") is not None else ""
    if kind == "start":
        return f"Starting card is: {fmt(event['card'])}"
    if kind == "start_skip":
        if event["face"] == "4":
            return "The starting 4 skips the first player!"
        return "King acts like a 4 with only 2 players, first player skipped."
    if kind == "start_reverse":
        return "The starting King reverses the direction of play."
    if kind == "play":
        return f"{who} played {fmt(event['card'])}. Cards left: {event['cards_left']}"
    if kind == "penalty":
        return (f"{event['count']} cards are now owed. The next player must stack a "
                f"{event['face']} or draw {event['count']}.")
    if kind == "skip":
        return "A 4 means the next player is skipped!"
    if kind == "skip_draw":
        return f"{who} was skipped after knocking: {who}'s next turn is draw-only."
    if kind == "reverse":
        return "A King! The direction of play reverses!"
    if kind == "suit_chosen":
        return f"{who} changed the suit to {event['suit']}"
    if kind == "knock":
        return f"{who} knocks on the table."
    if kind == "callout":
        target = name(event["target"])
        if event["ok"]:
            return f"{who} calls out {target}: no knock! {target}'s next turn is draw-only."
        return f"{who} calls out {target}, but there was nothing to call out."
    if kind == "draw" and event.get("reason"):
        why = "knocked with more than one card" if event["reason"] == "false_knock" \
            else "made a false call-out"
        text = f"{who} {why} and draws a penalty card."
        if event.get("cards"):
            text += " (" + ", ".join(fmt(c) for c in event["cards"]) + ")"
        return text
    if kind == "draw":
        text = f"{who} draws {event['count']} card(s)."
        if event.get("cards"):
            text += " (" + ", ".join(fmt(c) for c in event["cards"]) + ")"
        return text
    if kind == "reshuffle":
        return "The deck is empty! Shuffling the played cards back in..."
    if kind == "out_pending":
        return f"{who} is out of cards, but the penalty is still owed: if it comes back to them, they're back in the game!"
    if kind == "round_over":
        return f"ROUND OVER! {who} ran out of cards."
    if kind == "stalemate":
        return f"ROUND OVER! Nobody can move and the deck is empty. {who} holds the fewest points."
    return kind


# ----------------------------------------------------------------------- game

class Game:
    """One round of Kill Your Neighbor.

    hands/deck are used in place (not copied), so a caller that keeps a reference to `hands`
    can score the final hands after the round.
    """

    def __init__(self, hands, deck, startingCard, startEffects=True, rng=None):
        self.rng = rng or random.Random()
        self.hands = hands
        self.deck = deck
        self.seatCount = len(hands)
        self.pile = [startingCard]
        self.currentSuit = startingCard[1]
        self.currentFace = startingCard[0]   # face of the last non-Joker card played (a Joker keeps it)
        self.turn = self.rng.randrange(self.seatCount)
        self.direction = 1
        self.pendingDraw = 0
        self.penaltyFace = ""
        self.phase = "play"          # "play" | "choose_suit" | "over"
        self.winner = None
        self.events = []             # full history; use view_events() to read it
        self._advanceAfterSuit = True
        self._stalled = 0            # consecutive turns where nothing could be drawn
        self._out = []               # seats that played their last card as a 2 or Joker, while its penalty is still unsettled
        self._init_knock()

        if startEffects in (True, "y", "Y"):
            self._applyStartEffects(startingCard)
        self._emit("start", card=startingCard, front=True)

    def _init_knock(self):
        n = self.seatCount
        self.knocked = [False] * n   # has this seat knocked since reaching 1 card
        self.watch = None            # seat that just reached 1 card, whose knock deadline is the next action
        self.caught = []             # seats whose deadline passed without a knock (can be called out)
        self.drawOnly = []           # called out, or skipped after knocking: their next turn may only draw
        self.badKnocks = [0] * n     # knocks made with more than 1 card
        self.badCalls = [0] * n      # call-outs of someone who was not caught

    # ---- public API

    def apply(self, seat, action):
        """Apply one action by one seat. Returns the new events (unredacted; use redact())."""
        if self.phase == "over":
            raise IllegalAction("The round is over.")
        if seat != self.turn:
            raise IllegalAction("It is not your turn.")
        if not isinstance(action, dict):
            raise IllegalAction("Bad action.")
        mark = len(self.events)
        kind = action.get("type")

        if self.phase == "choose_suit":
            if kind != "suit" or action.get("suit") not in SUITS:
                raise IllegalAction("Choose a suit.")
            self.currentSuit = action["suit"]
            self._emit("suit_chosen", seat=seat, suit=self.currentSuit)
            self.phase = "play"
            if self._advanceAfterSuit:
                self._nextTurn(0)
            self._advanceAfterSuit = True
        elif kind == "draw":
            self._actionTaken(seat)
            drawn = self._doDraw(seat)
            if self._finishIfOut():
                return self.events[mark:]
            self._nextTurn(0)
            self._noteDraw(drawn)
        elif kind == "play":
            if seat in self.drawOnly:
                raise IllegalAction("This turn you can only draw.")
            self._doPlay(seat, action.get("index"))
        else:
            raise IllegalAction("Unknown action.")
        return self.events[mark:]

    def knock(self, seat):
        """Knock on the table. Returns the new events."""
        self._check_call(seat)
        mark = len(self.events)
        count = len(self.hands[seat])
        if count == 1:
            if self.knocked[seat]:
                return []
            self.knocked[seat] = True
            self._emit("knock", seat=seat, late=seat in self.caught)
        else:
            self.badKnocks[seat] += 1
            self._emit("knock", seat=seat, late=False, bad=True, free=self.badKnocks[seat] <= 1)
            if self.badKnocks[seat] > 1:
                self._penaltyCard(seat, "false_knock")
        return self.events[mark:]

    def callout(self, caller, target):
        """Accuse `target` of not knocking. Returns the new events."""
        self._check_call(caller)
        if not isinstance(target, int) or isinstance(target, bool) or not 0 <= target < self.seatCount \
                or target == caller:
            raise IllegalAction("Pick another player.")
        mark = len(self.events)
        if target in self.drawOnly:
            return []                    # somebody was a moment quicker: not a false alarm, nothing to do
        pending = target == self.watch and not self.knocked[target]    # at 1 card, no knock yet
        if target in self.caught or pending:
            if target in self.caught:
                self.caught.remove(target)
            if pending:
                self.watch = None
            self.drawOnly.append(target)
            self._emit("callout", seat=caller, target=target, ok=True)
        else:
            self.badCalls[caller] += 1
            self._emit("callout", seat=caller, target=target, ok=False, free=self.badCalls[caller] <= 1)
            if self.badCalls[caller] > 1:
                self._penaltyCard(caller, "false_callout")
        return self.events[mark:]

    def _check_call(self, seat):
        if self.phase == "over":
            raise IllegalAction("The round is over.")
        if not isinstance(seat, int) or isinstance(seat, bool) or not 0 <= seat < self.seatCount:
            raise IllegalAction("Bad seat.")

    def _penaltyCard(self, seat, reason):
        drawn = self._drawCards(seat, 1)
        self._emit("draw", seat=seat, count=len(drawn), cards=drawn, forced=True, reason=reason)

    def _actionTaken(self, seat):
        """`seat` is about to play or draw: that closes other seats' knock deadlines and its own call-out window."""
        if self.watch is not None and self.watch != seat and not self.knocked[self.watch]:
            if self.watch not in self.caught:
                self.caught.append(self.watch)
        if self.watch != seat:
            self.watch = None
        if seat in self.caught:
            self.caught.remove(seat)

    def _resync(self, seat):
        """A seat that no longer holds exactly 1 card has nothing left to knock about."""
        if len(self.hands[seat]) != 1:
            self.knocked[seat] = False
            if self.watch == seat:
                self.watch = None
            if seat in self.caught:
                self.caught.remove(seat)

    def view(self, seat):
        """What `seat` (a number, or None for the shared table screen) is allowed to know."""
        top = self.pile[-1]
        v = {
            "seat": seat,
            "phase": self.phase,
            "turn": self.turn,
            "direction": self.direction,
            "top": list(top),
            "currentSuit": self.currentSuit,
            "currentFace": self.currentFace,
            "pendingDraw": self.pendingDraw,
            "penaltyFace": self.penaltyFace,
            "handCounts": [len(h) for h in self.hands],
            "deckCount": len(self.deck),
            "winner": self.winner,
            "calledOut": list(self.drawOnly),
            # knocks happen out loud at the table, so who has knocked (at 1 card) is public
            "knocked": [s for s in range(self.seatCount) if self.knocked[s] and len(self.hands[s]) == 1],
        }
        if seat is not None:
            hand = self.hands[seat]
            v["hand"] = [list(c) for c in hand]
            if seat == self.turn and self.phase == "play" and seat not in self.drawOnly:
                v["legal"] = [i for i, c in enumerate(hand)
                              if canPlay(c, self.currentFace, self.currentSuit, self.penaltyFace)]
            elif seat == self.turn and self.phase == "play":
                v["legal"] = []
            if seat == self.turn and self.phase == "choose_suit":
                v["legalSuits"] = list(SUITS)
        return v

    def to_dict(self):
        """Everything needed to rebuild this round exactly (JSON-safe). Includes every hand, so it is
        as private as the server's memory: store it only where the server's own files live."""
        state = self.rng.getstate()
        return {
            "hands": [[list(c) for c in h] for h in self.hands],
            "deck": [list(c) for c in self.deck],
            "pile": [list(c) for c in self.pile],
            "currentSuit": self.currentSuit, "currentFace": self.currentFace, "turn": self.turn, "direction": self.direction,
            "pendingDraw": self.pendingDraw, "penaltyFace": self.penaltyFace,
            "phase": self.phase, "winner": self.winner, "events": self.events,
            "advanceAfterSuit": self._advanceAfterSuit, "stalled": self._stalled, "out": list(self._out),
            "knocked": list(self.knocked), "watch": self.watch, "caught": list(self.caught),
            "drawOnly": list(self.drawOnly), "badKnocks": list(self.badKnocks),
            "badCalls": list(self.badCalls),
            "rng": [state[0], list(state[1]), state[2]],
        }

    @classmethod
    def from_dict(cls, data):
        """Inverse of to_dict. Raises ValueError/KeyError/TypeError on damaged data."""
        g = cls.__new__(cls)
        g.hands = [[list(c) for c in h] for h in data["hands"]]
        g.deck = [list(c) for c in data["deck"]]
        g.pile = [list(c) for c in data["pile"]]
        g.seatCount = len(g.hands)
        g.currentSuit, g.turn, g.direction = data["currentSuit"], data["turn"], data["direction"]
        # games saved before this field existed: the face of the last non-Joker card on the pile
        g.currentFace = data.get("currentFace") or next((c[0] for c in reversed(g.pile) if c[0] != "Joker"), "Joker")
        g.pendingDraw, g.penaltyFace = data["pendingDraw"], data["penaltyFace"]
        g.phase, g.winner = data["phase"], data["winner"]
        g.events = data["events"]
        g._advanceAfterSuit, g._stalled = data["advanceAfterSuit"], data["stalled"]
        if g.phase not in ("play", "choose_suit", "over") or not g.pile or not 0 <= g.turn < g.seatCount:
            raise ValueError("damaged game")
        g._out = [x for x in data.get("out", []) if isinstance(x, int) and 0 <= x < len(g.hands)]
        g._init_knock()                  # games saved before the knock rule simply start with none pending
        n = g.seatCount
        for key, attr in (("knocked", "knocked"), ("badKnocks", "badKnocks"), ("badCalls", "badCalls")):
            if key in data:
                if not isinstance(data[key], list) or len(data[key]) != n:
                    raise ValueError("damaged game")
                setattr(g, attr, list(data[key]))
        for key in ("caught", "drawOnly"):
            vals = data.get(key, [])
            if not isinstance(vals, list) or any(not isinstance(x, int) or not 0 <= x < n for x in vals):
                raise ValueError("damaged game")
            setattr(g, key, list(vals))
        g.watch = data.get("watch")
        if g.watch is not None and (not isinstance(g.watch, int) or not 0 <= g.watch < n):
            raise ValueError("damaged game")
        g.rng = random.Random()
        r = data["rng"]
        g.rng.setstate((r[0], tuple(r[1]), r[2]))
        return g

    def view_events(self, seat, since=0):
        return [redact(e, seat) for e in self.events[since:]]

    # ---- internals

    def _emit(self, kind, front=False, **fields):
        event = {"kind": kind, **fields}
        if front:
            # the start card is announced before any start-of-round effect
            self.events.insert(0, event)
        else:
            self.events.append(event)

    def _applyStartEffects(self, card):
        face = card[0]
        if face == "2":
            self.pendingDraw, self.penaltyFace = 2, "2"
        elif face == "Joker":
            self.pendingDraw, self.penaltyFace = 5, "Joker"
        elif face == "4":
            self._emit("start_skip", seat=self.turn, face="4")
            self.turn = (self.turn + self.direction) % self.seatCount
        elif face == "K":
            self.direction = -self.direction
            self._emit("start_reverse")
            if self.seatCount == 2:
                self._emit("start_skip", seat=self.turn, face="K")
                self.turn = (self.turn + self.direction) % self.seatCount
        elif face == "J":
            self.phase = "choose_suit"
            self._advanceAfterSuit = False  # the same seat that picks the suit also plays first

    def _nextTurn(self, skip):
        self.turn = (self.turn + self.direction * (1 + skip)) % self.seatCount

    def _holdSkipped(self, seat):
        """`seat` is being skipped. If it has knocked on its last card, its next turn is draw-only."""
        if len(self.hands[seat]) == 1 and self.knocked[seat] and seat not in self.drawOnly:
            self.drawOnly.append(seat)
            self._emit("skip_draw", seat=seat)

    def _drawCards(self, seat, count):
        drawn = []
        for _ in range(count):
            if len(self.deck) == 0 and len(self.pile) > 1:
                top = self.pile.pop()
                self.deck.extend(self.pile)
                self.pile.clear()
                self.pile.append(top)
                self._emit("reshuffle")
            if len(self.deck) == 0:
                break
            card = self.deck.pop(self.rng.randrange(len(self.deck)))
            self.hands[seat].append(card)
            drawn.append(card)
        self._resync(seat)
        return drawn

    def _doDraw(self, seat, forced=False):
        howMany = self.pendingDraw if self.pendingDraw > 0 else 1
        drawn = self._drawCards(seat, howMany)
        self._emit("draw", seat=seat, count=len(drawn), cards=drawn, forced=forced)
        self.pendingDraw = 0
        self.penaltyFace = ""
        if seat in self.drawOnly:
            self.drawOnly.remove(seat)
        return drawn

    def _finishIfOut(self):
        """A seat that went out on a 2 or Joker wins once the penalty is settled (nobody stacked it back) and its hand is
        still empty. If several went out on the same stack, the first of them wins."""
        if self.pendingDraw > 0 or not self._out:
            return False
        out = [s for s in self._out if not self.hands[s]]
        if not out:
            self._out = []
            return False
        self.phase = "over"
        self.winner = out[0]
        self._emit("round_over", seat=self.winner)
        return True

    def _noteDraw(self, drawn):
        """Draws are never automatic (an automatic draw would tell the table a player had nothing playable), so a
        seat with no legal card has to ask to draw. If every seat in a row draws nothing, the round is a stalemate."""
        self._stalled = self._stalled + 1 if len(drawn) == 0 else 0
        if self._stalled >= self.seatCount:
            self._stalemate()

    def _stalemate(self):
        scores = [scoreHand(h) for h in self.hands]
        self.winner = scores.index(min(scores))
        self.phase = "over"
        self._emit("stalemate", seat=self.winner)

    def _doPlay(self, seat, index):
        hand = self.hands[seat]
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(hand):
            raise IllegalAction("No such card.")
        top = self.pile[-1]
        card = hand[index]
        if not canPlay(card, self.currentFace, self.currentSuit, self.penaltyFace):
            if self.penaltyFace != "":
                raise IllegalAction(f"Only a {self.penaltyFace} can stack on a {self.penaltyFace}.")
            if top[0] == "Joker":
                raise IllegalAction(f"{cardText(card)} doesn't match the {self.currentFace} of {self.currentSuit} under the Joker.")
            raise IllegalAction(f"{cardText(card)} can't go on {cardText(top)}.")

        self._actionTaken(seat)
        hand.pop(index)
        self.pile.append(card)
        self._stalled = 0
        if card[0] != "Joker":
            self.currentSuit = card[1]
            self.currentFace = card[0]
        if card[0] == "2":
            self.pendingDraw += 2
            self.penaltyFace = "2"
        elif card[0] == "Joker":
            self.pendingDraw += 5
            self.penaltyFace = "Joker"
        self._emit("play", seat=seat, card=card, cards_left=len(hand))
        if self.pendingDraw > 0:
            self._emit("penalty", count=self.pendingDraw, face=self.penaltyFace)

        if len(hand) == 0:
            if self.pendingDraw > 0:
                # going out on a 2 or Joker is not final: the penalty can be stacked and passed back, which puts the
                # cards back in this seat's hand. The round ends when somebody finally has to draw it (see _finishIfOut).
                self._out.append(seat)
                self._emit("out_pending", seat=seat)
                self._nextTurn(0)
                return
            self.phase = "over"
            self.winner = seat
            self._emit("round_over", seat=seat)
            return

        if len(hand) == 1:
            self.knocked[seat] = False
            self.watch = seat            # must knock before the next player acts

        skip = 0
        if card[0] == "4":
            skip = 1
            self._emit("skip")
        elif card[0] == "K":
            if self.seatCount == 2:
                skip = 1                 # reversing a two-seat table changes nothing, so a King skips the other seat like a 4
                self._emit("skip")
            else:
                self.direction = -self.direction
                self._emit("reverse")
        elif card[0] == "J":
            self.phase = "choose_suit"   # the turn passes once the suit is chosen
            self._advanceAfterSuit = True
            return
        if skip:
            self._holdSkipped((self.turn + self.direction) % self.seatCount)
        self._nextTurn(skip)
