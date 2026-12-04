import random
from settings import SUITS, FACES, HAND_SIZE, RED, YELLOW, RESET, LIME, BLUE
from output import input, print

#With the above defined, the components necessary to build a deck are compiled
def buildDeck(numDecks):
    deck = []   #create a variable to save the end result into memory
    input("\nNow, a set of '"+ YELLOW+"for loops"+RESET+"' build the deck. A "+ YELLOW+"loop"+RESET+" repeats the indented lines under it, once per item, so it will assign every face (2, 3, ..J, Q, K..) to every suit (spades, clubs, hearts or diamonds) in each pool once for each of the decks you just chose to use.\n\n"+BLUE+"..."+RESET+"\n")
    print(
        f"{YELLOW}for d in range({numDecks}){RESET}:\n"
        f"#for the {numDecks} 'd for decks' you just selected\n"
        f"     "+YELLOW+"for suit in SUITS"+RESET+":\n"    
        f"     #for each suit in the SUITS constant, it will be assigned a-\n"
        f"                "+YELLOW+"for face in FACES"+RESET+":\n"
        f"                 #for each face in the FACES constant, bolt it to each available suit\n"
                            )
    input(f"{LIME}...{RESET}\n")
    for d in range(numDecks):
        #check against the number of decks the player selects
        for suit in SUITS:
            #for each suit in the SUITS constant ->
            for face in FACES:
                #for each face in the FACES constant ->
                deck.append([face, suit])
                #iterate through the list to connect every face to every suit once
        #The game comes with jokers for extra sauce. 50 points/5 cards each!
        deck.append(["Joker", "none"])
        deck.append(["Joker", "none"])    #INSIDE the deck loop, so every deck gets its own 2 jokers
    input(f"Selected cards are then added to the deck with "+ YELLOW+"'append'"+ RESET+".\nExample: deck."+ YELLOW+"append"+ RESET+"(face + \" of \" + suit)\n"+ BLUE+"..."+ RESET+"\n")
    input(f"The outer loop (range(numDecks)) will iterate {numDecks} times, for example, since that was the number you chose, the middle loop 4 times (once for every suit), and the inner loop once for every face.\n{RED}...{RESET}\n")
    #OUTSIDE the deck loop, so it doesn't loop endlessly
    return deck

def makeHands(playerCount):
    hands = [] #create the variable for player's hands
    for n in range(playerCount): 
        #n is a throwaway variable only used in this loop, and the +1 will keep it iterating until all CPUs are dealt for
        hands.append([])    #add the number of CPU entities to the number of hands total
    return hands

def dealHands(deck, hands):
    while len(hands[0]) < HAND_SIZE:
        #player 1 is position 0; while their hand is below the hand size, deal
        for hand in hands:  #We want a random card put in the hand and removed from the deck variable
            position = random.randint(0, len(deck) -1)  #picks a random card from what's left until HAND_SIZE is no longer greater
            card = deck.pop(position)   #removes the card from the deck as 'card'
            hand.append(card)   #puts it in player's hand
    print("All players have been dealt their cards.\n")
    #dealHands doesn't return anything because it's just manupilating data, not creating it

def flipStartingCard(deck):
    #Now we need to pick a starting card at random, and we have a lot of code already done from the deck creation
    #No for loop is needed this time since we're only picking and assigning a single card
    position = random.randint(0, len(deck) - 1)
    return deck.pop(position)
    #buildDeck, makeHands and flipStartingCard create something, so they return something

def createGame(numDecks, humanCount, cpuCount):
    deck = buildDeck(numDecks)
    hands = makeHands(humanCount + cpuCount)
    dealHands(deck, hands)
    startingCard = flipStartingCard(deck)
    return hands, deck, startingCard
    #createGame is the one that ties all of the functions together and returns all 3 results
    