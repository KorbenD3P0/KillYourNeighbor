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
"""
import random

from settings import SUITS, FACES, HAND_SIZE, CARDS_PER_DECK, scoreHand


class IllegalAction(ValueError):
    """Raised when a seat tries something the rules (or the turn order) don't allow."""


# ---------------------------------------------------------------- card rules

def isLegal(card, top, currentSuit, penaltyFace):
    if currentSuit == "none":
        # a game that starts on a Joker has no suit in play
        return True
    if card[0] == "J" or card[0] == "Joker":
        return True
    if card[1] == currentSuit or card[0] == top[0]:
        return True
    return False


def canPlay(card, top, currentSuit, penaltyFace):
    if penaltyFace != "":
        return card[0] == penaltyFace  # under a penalty only a matching 2 or Joker may be played
    return isLegal(card, top, currentSuit, penaltyFace)


def hasLegalCard(hand, top, currentSuit, penaltyFace):
    for card in hand:
        if canPlay(card, top, currentSuit, penaltyFace):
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
    if kind == "reverse":
        return "A King! The direction of play reverses!"
    if kind == "suit_chosen":
        return f"{who} changed the suit to {event['suit']}"
    if kind == "draw":
        text = f"{who} draws {event['count']} card(s)."
        if event.get("cards"):
            text += " (" + ", ".join(fmt(c) for c in event["cards"]) + ")"
        return text
    if kind == "reshuffle":
        return "The deck is empty! Shuffling the played cards back in..."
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
        self.turn = self.rng.randrange(self.seatCount)
        self.direction = 1
        self.pendingDraw = 0
        self.penaltyFace = ""
        self.phase = "play"          # "play" | "choose_suit" | "over"
        self.winner = None
        self.events = []             # full history; use view_events() to read it
        self._advanceAfterSuit = True
        self._stalled = 0            # consecutive turns where nothing could be drawn

        if startEffects in (True, "y", "Y"):
            self._applyStartEffects(startingCard)
        self._emit("start", card=startingCard, front=True)
        if self.phase == "play":
            self._settle()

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
            self._settle()
        elif kind == "draw":
            self._doDraw(seat)
            self._nextTurn(0)
            self._settle()
        elif kind == "play":
            self._doPlay(seat, action.get("index"))
        else:
            raise IllegalAction("Unknown action.")
        return self.events[mark:]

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
            "pendingDraw": self.pendingDraw,
            "penaltyFace": self.penaltyFace,
            "handCounts": [len(h) for h in self.hands],
            "deckCount": len(self.deck),
            "winner": self.winner,
        }
        if seat is not None:
            hand = self.hands[seat]
            v["hand"] = [list(c) for c in hand]
            if seat == self.turn and self.phase == "play":
                v["legal"] = [i for i, c in enumerate(hand)
                              if canPlay(c, top, self.currentSuit, self.penaltyFace)]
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
            "currentSuit": self.currentSuit, "turn": self.turn, "direction": self.direction,
            "pendingDraw": self.pendingDraw, "penaltyFace": self.penaltyFace,
            "phase": self.phase, "winner": self.winner, "events": self.events,
            "advanceAfterSuit": self._advanceAfterSuit, "stalled": self._stalled,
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
        g.pendingDraw, g.penaltyFace = data["pendingDraw"], data["penaltyFace"]
        g.phase, g.winner = data["phase"], data["winner"]
        g.events = data["events"]
        g._advanceAfterSuit, g._stalled = data["advanceAfterSuit"], data["stalled"]
        if g.phase not in ("play", "choose_suit", "over") or not g.pile or not 0 <= g.turn < g.seatCount:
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
        return drawn

    def _doDraw(self, seat, forced=False):
        howMany = self.pendingDraw if self.pendingDraw > 0 else 1
        drawn = self._drawCards(seat, howMany)
        self._emit("draw", seat=seat, count=len(drawn), cards=drawn, forced=forced)
        self.pendingDraw = 0
        self.penaltyFace = ""
        return drawn

    def _settle(self):
        """A seat with no legal card must draw; keep going until someone can actually act."""
        while self.phase == "play":
            top = self.pile[-1]
            if hasLegalCard(self.hands[self.turn], top, self.currentSuit, self.penaltyFace):
                return
            drawn = self._doDraw(self.turn, forced=True)
            self._nextTurn(0)
            self._stalled = self._stalled + 1 if len(drawn) == 0 else 0
            if self._stalled >= self.seatCount:
                self._stalemate()
                return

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
        if not canPlay(card, top, self.currentSuit, self.penaltyFace):
            if self.penaltyFace != "":
                raise IllegalAction(f"Only a {self.penaltyFace} can stack on a {self.penaltyFace}.")
            raise IllegalAction(f"{cardText(card)} can't go on {cardText(top)}.")

        hand.pop(index)
        self.pile.append(card)
        self._stalled = 0
        if card[0] != "Joker":
            self.currentSuit = card[1]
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
            self.phase = "over"
            self.winner = seat
            self._emit("round_over", seat=seat)
            return

        skip = 0
        if card[0] == "4":
            skip = 1
            self._emit("skip")
        elif card[0] == "K":
            self.direction = -self.direction
            self._emit("reverse")
        elif card[0] == "J":
            self.phase = "choose_suit"   # the turn passes once the suit is chosen
            self._advanceAfterSuit = True
            return
        self._nextTurn(skip)
        self._settle()
