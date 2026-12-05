from settings import LIME, YELLOW, BLUE, RESET, RED, SUITS
from output import input, print
from engine import Game, describe_event, isLegal, canPlay, hasLegalCard, cardText as cardName
from cpu import chooseSuitCPU, choose_action

#The rules themselves (legal plays, 2s, 4s, Kings, Jacks, Jokers, drawing) now live in engine.py so
#that the terminal and the online version share exactly one set of rules. This file is the terminal
#"client": it shows the table, asks the humans what to do, and passes the answers to the engine.

def displayHand(hand):
    for h, card in enumerate(hand):
        if card[0] == "Joker":
            print(f" {h + 1}. {BLUE}Joker{RESET}")
        else:
            print(
                f" {h + 1}. {BLUE}{card[0]}{RESET} of "
                f"{suitColor(card[1])}{card[1]}{RESET}"
            )
            #for each individual card h/hand from beginning to end, in order, from data source 'hand'

def suitColor(suit):
    if suit in ("Hearts", "Diamonds"):
        return RED
    return LIME

def coloredCard(card):
    if card[0] == "Joker":
        return f"{BLUE}Joker{RESET}"
    return f"{BLUE}{card[0]}{RESET} of {suitColor(card[1])}{card[1]}{RESET}"

def chooseSuitHuman():
    #like the card pick, numbered list validated wiht a flag
    for s in range(len(SUITS)):
        print(f" {s + 1}. {SUITS[s]}")
    picked = 0
    validPick = False
    while validPick == False:
        try:
            picked = int(input("\nWhich suit do you choose? "))
            if picked < 1 or picked > len(SUITS):
                print(f"\nPick a number from 1 to {len(SUITS)}")
            else:
                validPick = True
        except ValueError:
            print("\nEnter the number next to the suit.")
    return SUITS[picked - 1]

def runGame(hands, deck, startingCard, humanCount, cpuCount, startEffects):
    game = Game(hands, deck, startingCard, startEffects)
    shown = 0   # how many engine events have already been printed

    def seatName(seat):
        if seat < humanCount:
            return f"Player {seat + 1}"
        return f"CPU {seat - humanCount + 1}"

    def showNewEvents():
        #Narrate what the engine just did. The terminal is shared by every human, so it prints the
        #table's public view (a drawn card's identity is not shown to the whole room).
        nonlocal shown
        for event in game.view_events(None, shown):
            print("\n" + describe_event(event, seatName, None, coloredCard))
            if event["kind"] == "draw" and event.get("forced") and event["seat"] < humanCount:
                input("Press Enter")
        shown = len(game.events)

    while game.phase != "over":
        showNewEvents()
        if game.phase == "over":
            break
        seat = game.turn
        view = game.view(seat)
        who = seatName(seat)
        human = seat < humanCount

        if game.phase == "choose_suit":
            if human:
                if humanCount > 1:
                    input(f"Pass the device to {who} and press Enter.")
                action = {"type": "suit", "suit": chooseSuitHuman()}
            else:
                action = choose_action(view)
        else:
            top = game.pile[-1]
            if top[0] == "Joker":
                if game.currentSuit == "none":
                    topDisplay = f"{BLUE}Joker{RESET} (no suit in play)"
                else:
                    topDisplay = (
                        f"{BLUE}Joker{RESET} "
                        f"({suitColor(game.currentSuit)}{game.currentSuit}{RESET} in play)"
                    )
            else:
                topDisplay = coloredCard(top)
                if game.currentSuit != top[1]:
                    topDisplay += (
                        f" ({suitColor(game.currentSuit)}{game.currentSuit}{RESET} in play)"
                    )
            print(f"\nTop Card: {topDisplay}")

            if human:
                action = askHuman(game, view, who, humanCount)
            else:
                action = choose_action(view)
        game.apply(seat, action)

    showNewEvents()
    return game.winner

def askHuman(game, view, who, humanCount):
    #Ask a human seat what to do. Rule checks use the engine's own functions, so the messages
    #here are only friendlier wording; apply() would refuse an illegal card either way.
    if view["pendingDraw"] > 0:
        print(f"{view['pendingDraw']} cards are owed! Play a {view['penaltyFace']} to stack, or draw {view['pendingDraw']}.")
    if humanCount > 1:
        input(f"Pass the device to {who} and press Enter to view your hand.")
    print(f"{who}'s turn. Your hand: ")
    hand = view["hand"]
    displayHand(hand)
    top = game.pile[-1]
    while True:
        choice = input(
            "\nWhich card number do you want to play, or enter D to draw? "
        ).strip()
        if choice.lower() == "d":
            return {"type": "draw"}
        try:
            chosen = int(choice)
        except ValueError:
            print("Enter a card number or D to draw.")
            continue
        if chosen < 1 or chosen > len(hand):
            print(f"Pick a number from 1 to {len(hand)}")
        elif (chosen - 1) not in view["legal"]:
            if view["penaltyFace"] != "":
                print(f"\n{view['pendingDraw']} cards are owed! Only a {view['penaltyFace']} can stack on a {view['penaltyFace']}")
            else:
                print(f"\n{cardName(hand[chosen - 1])} can't go on {cardName(top)}.")
        else:
            return {"type": "play", "index": chosen - 1}
