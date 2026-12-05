from settings import LIME, YELLOW, BLUE, RESET, RED, SUITS
from output import input, print
import random

def cardName(card):
    #name the cards in your hand for when you refer to them in the game
    if card[0] == "Joker": #Jokers are the only different card, so it's all we need to check against
        return "Joker"
    return card[0] + " of "+ card[1]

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

def isLegal(card, top, currentSuit, penaltyFace):
    if currentSuit == "none":
        #if a game starts with a Joker, no suit is assigned
        return True
    if card[0] == "J" or card[0] == "Joker":
        #card[0] is the 'face' part of the card, not the player
        return True
    if card [1] == currentSuit or card [0] == top[0]:
        #card[1] is the suit, top[0] is the last face played, since a match is legal
        return True
    return False #If no matches, not a legal card/play

def canPlay(card, top, currentSuit, penaltyFace):
    #needed a new function to stop asking for a play when there's an active penalty
    if penaltyFace != "":
        return card[0] == penaltyFace #under a penalty, only a matching 2 or Joker
    return isLegal(card, top, currentSuit, penaltyFace)

def hasLegalCard(hand, top, currentSuit, penaltyFace):
    #Mainly used to check CPU hands each round to know if play is possible or whether to draw 1
    for card in hand: 
        #check every card in yuor hand until one matches
        if canPlay(card, top, currentSuit, penaltyFace):
            #when a match is found, return
            return True
    #otherwise you don't have a playable card in hand
    return False

def drawCard(hand, deck, lastPlayed):
    #lastPlayed comes in so an empty deck can be refilled from the pile
    if len(deck) == 0:
        print("The deck is empty! Shuffling the played cards back in...")
        topCard = lastPlayed.pop() #Keep the top card showing
        while len(lastPlayed) > 0: 
            deck.append(lastPlayed.pop())
        lastPlayed.append(topCard)
    if len(deck) > 0:
        position = random.randint(0, len(deck) -1)
        #Draw a random card from a random place in the deck, and remove it (-1)
        hand.append(deck.pop(position))

def chooseSuitCPU(hand):
    #CPU should pick the suit it holds the most of
    bestSuit = ""
    bestCount = 0
    #create variables to hold suit and count data
    for suit in SUITS:
        count = 0
        for card in hand:
            if card[1] == suit:
                count = count +1
                #iterate through every card and count suits
        if count > bestCount:
            bestCount = count
            bestSuit = suit
    if bestSuit == "":
        #if all they hold is a Joker, there's no suit to assign
        bestSuit = SUITS[random.randint(0, len(SUITS) - 1)]
    return bestSuit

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
    playerCount = humanCount + cpuCount
    lastPlayed = [startingCard]       # the pile; the top card is lastPlayed[-1]
    currentSuit = startingCard[1]     # the suit a play must match (a Jack will change it)
    turn = random.randrange(playerCount)
    direction = 1                     # a King will flip this to -1
    roundOver = False                 # tracks the game status
    pendingDraw = 0                   # keep track of penalty card count
    penaltyFace = ""                  # keep track of penalty card type

    if startEffects == "y":     #if effects active, a 2 or Joker is valid if first card
        if startingCard[0] == "2":
            pendingDraw = 2
            penaltyFace = "2"
        elif startingCard[0] == "Joker":
            pendingDraw = 5
            penaltyFace = "Joker"
        elif startingCard[0] == "4":
            print("The starting 4 skips the first player!")
            turn = (turn + direction) % playerCount
        elif startingCard[0] == "K":
            direction = -direction
            if playerCount ==2:
                print("King acts like a 4 with only 2 players, first player skipped.")
                turn = (turn + direction) % playerCount
        elif startingCard[0] == "J":
            if turn < humanCount:
                print(f"Starting Jack lets Player {turn + 1} pick the suit!")
                if humanCount > 1:
                    input(f"Pass the device to Player {turn + 1} and press Enter.")
                currentSuit = chooseSuitHuman()
            else:
                currentSuit = chooseSuitCPU(hands[turn])
                cpuNumber = turn - humanCount + 1
                print(f"The starting Jack lets CPU {cpuNumber} choose the suit: {currentSuit}")
    
    if startingCard[0] == "Joker":
        startingDisplay = f"{BLUE}Joker{RESET}"
    else:
        startingDisplay = (
            f"{BLUE}{startingCard[0]}{RESET} of "
            f"{suitColor(startingCard[1])}{startingCard[1]}{RESET}"
    )

    print(f"Starting card is: {startingDisplay}")
    while roundOver == False:
        top = lastPlayed[-1] #tell the program that the last card played (-1) is the card to remember 
        if top[0] == "Joker":
            if currentSuit == "none":
                topDisplay = f"{BLUE}Joker{RESET} (no suit in play)"
            else:
                topDisplay = (
                    f"{BLUE}Joker{RESET} "
                    f"({suitColor(currentSuit)}{currentSuit}{RESET} in play)"
                )
        else:
            topDisplay = (
                f"{BLUE}{top[0]}{RESET} of "
                f"{suitColor(top[1])}{top[1]}{RESET}"
            )
            if currentSuit != top[1]:
                topDisplay += (
                    f" ({suitColor(currentSuit)}{currentSuit}{RESET} in play)"
                )

        print(f"\nTop Card: {topDisplay}")
        if turn < humanCount:
            who = f"Player {turn + 1}"
        else:
            who = f"CPU {turn - humanCount + 1}"

        cardPlayed = False
        card = None
        skip = 0 #keep track of how many 

        if hasLegalCard(hands[turn], top, currentSuit, penaltyFace) == False:
            #nobody can stack, so this player draws what has accumulated
            if pendingDraw >0:
                howMany = pendingDraw
            else:
                howMany = 1
            if turn < humanCount:
                input(f"{who} draws {howMany} card(s).\nPress Enter")
            for d in range(howMany):
                drawCard(hands[turn], deck, lastPlayed)
            print(f"{who} draws {howMany} card(s).")
            #drawing clears the penalty and ends the turn
            pendingDraw = 0
            penaltyFace = ""

        #This block runs a check for a legal card in the currently playing hand each round
        elif turn < humanCount:
            if pendingDraw > 0: 
                print(f"{pendingDraw} cards are owed! Play a {penaltyFace} to stack, or draw {pendingDraw}.")
            if humanCount > 1:
                input(f"Pass the device to {who} and press Enter to view your hand.")
            print(f"{who}'s turn. Your hand: ")
            displayHand(hands[turn])
            chosen = 0
            drewCards = False
            turnActionSelected = False
            while turnActionSelected == False:
                choice = input(
                    "\nWhich card number do you want to play, or enter D to draw? "
                ).strip()
                if choice.lower() == "d":
                    howMany = pendingDraw if pendingDraw > 0 else 1
                    for d in range(howMany):
                        drawCard(hands[turn], deck, lastPlayed)
                    print(f"\n{who} draws {howMany} card(s).")
                    pendingDraw = 0
                    penaltyFace = ""
                    drewCards = True
                    turnActionSelected = True
                    continue
                try:
                    chosen = int(choice)
                    if chosen < 1 or chosen > len(hands[turn]):
                        print(f"Pick a number from 1 to {len(hands[turn])}")
                        #The print needs to know to pick from the amount of hands that exist
                    elif canPlay(hands[turn][chosen - 1], top, currentSuit, penaltyFace) == False:
                        if penaltyFace != "":
                            print(f"\n{pendingDraw} cards are owed! Only a {penaltyFace} can stack on a {penaltyFace}")
                        else:
                            print(f"\n{cardName(hands[turn][chosen - 1])} can't go on {cardName(top)}.")
                        #The print statement needs to update to whatever card was played
                    else:
                        turnActionSelected = True
                except ValueError:
                    print("Enter a card number or D to draw.")
            if drewCards == False:
                card = hands[turn].pop(chosen - 1)
                cardPlayed = True
        else:
            for i in range(len(hands[turn])):
                if cardPlayed == False and canPlay(hands[turn][i], top, currentSuit, penaltyFace):
                    card = hands[turn].pop(i)
                    cardPlayed = True

        if cardPlayed: 
            lastPlayed.append(card)
            #recycle startingCard logic here
            if card[0] != "Joker":
                currentSuit = card[1]
            if card[0] == "2":
                pendingDraw = pendingDraw + 2
                penaltyFace = "2"
            elif card[0] == "Joker":
                pendingDraw = pendingDraw + 5
                penaltyFace = "Joker"            
            print(f"\n{who} played {cardName(card)}. Cards left: {len(hands[turn])}")
            
            if pendingDraw > 0:
                print(f"\n{pendingDraw} cards are now owed. The next player must stack a {penaltyFace} or draw {pendingDraw}.")
            if card[0] == "4":
                skip = 1
                print("\nA 4 means the next player is skipped!")
            elif card[0] == "K":
                direction =-direction
                print("\nA King! The direction of play reverses!")
            elif card [0] == "J" and len(hands[turn]) > 0:
                if turn < humanCount:
                    currentSuit = chooseSuitHuman()
                else:
                    currentSuit = chooseSuitCPU(hands[turn])
                print(f"{who} changed the suit to {currentSuit}")

            if len(hands[turn]) == 0:
                roundOver = True

        if roundOver == False:
            turn = (turn + direction * (1 + skip)) % playerCount

    print(f"\nROUND OVER! {who} ran out of cards.")
    return turn #keep track of who went out