"""CPU decisions.

A CPU is handed exactly what a human in its seat would see: the dict from Game.view(seat).
That contains its own hand and public facts only, so a CPU cannot know any other hand.
"""
import random

from settings import SUITS


def chooseSuitCPU(hand):
    #CPU should pick the suit it holds the most of
    bestSuit = ""
    bestCount = 0
    for suit in SUITS:
        count = 0
        for card in hand:
            if card[1] == suit:
                count = count + 1
        if count > bestCount:
            bestCount = count
            bestSuit = suit
    if bestSuit == "":
        #if all they hold is a Joker, there's no suit to assign
        bestSuit = SUITS[random.randint(0, len(SUITS) - 1)]
    return bestSuit


def choose_action(view):
    """Pick an action from this seat's view."""
    if view["phase"] == "choose_suit":
        return {"type": "suit", "suit": chooseSuitCPU(view["hand"])}
    legal = view.get("legal", [])
    if legal:
        return {"type": "play", "index": legal[0]}  # first playable card, like the original CPU
    return {"type": "draw"}
