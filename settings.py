#As a functional program, like functions and data would be separated
#by similarities. Constants like the card types, losing score and 
#other game data will be grouped into this file

LIME = "\033[38;2;188;209;35m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
RESET = "\033[0m"

SUITS = ["Hearts", "Diamonds", "Clubs", "Spades"] #Define the 4 suits
FACES = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"] #Define all faces

HAND_SIZE = 7 #Starting hands are always 7
LOSING_SCORE = 300 #Determine what ends the game
MIN_PLAYERS = 2 #humans + CPUs needed to start a game
MAX_PLAYERS = 6 #a table seats at most this many players, people and CPUs together (raise this one number to allow more)

CARDS_PER_DECK = len(SUITS) * len(FACES) + 2 #4 suits x 13 faces, plus 2 jokers

CARD_POINTS = {
    **{str(rank): 5 for rank in range(2, 10)},
    "10": 10, "J": 10, "Q": 10, "K": 10,
    "A": 40, "Joker": 50,
}

def scoreHand(hand):
    return sum(CARD_POINTS[card[0]] for card in hand)