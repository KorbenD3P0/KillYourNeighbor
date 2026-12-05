#Deb confirmed that a main.py is necessary
from settings import (
    LIME, RED, GREEN, YELLOW, RESET, BLUE, HAND_SIZE, CARDS_PER_DECK,
    LOSING_SCORE, scoreHand,
)
from dealDeck import createGame #Import the main function creating the game components
from gameLoop import runGame #Import the main function running the game loop
from output import input, print

print(LIME+"\nWelcome to Kill Your Neighbor! "+RESET+"I'll be teaching you a card game and some basic python code.")
input(f"Press {RED}enter/return{RESET} to continue...\n")
print(f"These messages are displayed via the {YELLOW}'print'{RESET}, function, like {YELLOW}print{RESET}(\"Hello, World!\")")
input(f"Press {YELLOW}enter/return{RESET} to continue...\n")
print(f"A {BLUE}'constant'{RESET} is a (usually capitalized) value defined once at the top that the program never changes, like suits and faces.\nExample: "+BLUE+"SUITS = [\"Hearts\", \"Diamonds\", \"Clubs\", \"Spades\"]"+RESET)
input(f"{GREEN}...{RESET}\n")
print(f"Hand size ({BLUE}7 per player{RESET}) and the losing score ({BLUE}{LOSING_SCORE}{RESET}) are also both defined as {BLUE}constants{RESET}.\n")

def playerName(player, humanCount):
    if player < humanCount:
        return f"Player {player + 1}"
    return f"CPU {player - humanCount + 1}"

def getSetup():
    #Begin the process by assigning vital variables
    numDecks = 0
    validInput = False

    while validInput == False:
        try:
            numDecks = int(input(YELLOW+"How many decks are we using today? "+RESET)) 
            if numDecks >= 1:
                validInput = True
            else:
                print("You need at least 1 deck!")
        except ValueError: #A ValueError is used with integers
            print("Invalid response! Try entering numbers.")
        #My family believes more decks = more pissed off neighbors
    print(f"\nThat question was asked inside of an {YELLOW}'input'{RESET} function, used to collect data from users. That {numDecks} is being assigned to a {BLUE}'variable'{RESET} called {BLUE}'numDecks'{RESET}, and referencing it in the program is how I can correctly say every time you play that you chose {BLUE}{numDecks}{RESET} deck(s)!\n")
    #moved the print statement to outside of the loop so that it only shows once a valid entry has been received

    humanCount = 0
    validInput = False
    while validInput == False:
        try:
            humanCount = int(input(YELLOW+"How many human players? "+RESET))
            if humanCount >= 1:
                validInput = True
            else:
                print("You need at least 1 human player!")
        except ValueError:
            print("Invalid response! Try entering numbers.")
    print(f"You chose {BLUE}{humanCount}{RESET} human player(s).\n")

    #A lone human needs at least 1 CPU to have an opponent; with 2+ humans, 0 CPUs is fine
    minCpu = 1 if humanCount == 1 else 0
    cpuCount = 0
    validInput = False
    while validInput == False:
        try:
            if minCpu == 0:
                cpuCount = int(input(YELLOW+"How many CPU friends are we playing with? (0 is fine with this many humans) \n"+RESET))
            else:
                cpuCount = int(input(YELLOW+"How many CPU friends are we playing with? \n"+RESET))
            if cpuCount >= minCpu:
                validInput = True
            else:
                print("You need at least 1 CPU to play against!")
        except ValueError:
            print("Invalid response! Try entering numbers.")
    print(f"\nThat {YELLOW}'input'{RESET} function was for specifying how many CPU players. That data is being assigned to a {BLUE}'variable'{RESET} called {BLUE}'cpuCount'{RESET}, and I can reference it to let you know that you chose {BLUE}{cpuCount}{RESET} CPUs to play against.\n")
    #moved the print statement to outside of the loop so that it only shows once a valid entry has been received

    startEffects = input("Should the starting card trigger its effect? (y/n) ").lower()
    #This decides if things like 2's, jokers, or other active cards take effect on the first play    

    #The below is a check for when players try to deal for more players than decks allow
    playerCount = humanCount + cpuCount
    cardsNeeded = playerCount * HAND_SIZE + 1 # Every active hand, plus the starting card
    chosenDecks = numDecks
    while numDecks * CARDS_PER_DECK < cardsNeeded:
        numDecks = numDecks + 1
    if numDecks > chosenDecks:
        print(f"{chosenDecks} deck(s) only has {chosenDecks * CARDS_PER_DECK} cards, but seven cards for {playerCount} players needs {cardsNeeded}. Added decks to accommodate, so now using {numDecks}.")
    return numDecks, humanCount, cpuCount, startEffects

def main():
    while True:
        numDecks, humanCount, cpuCount, startEffects = getSetup()
        playerCount = humanCount + cpuCount
        wins = [0] * playerCount
        totals = [0] * playerCount

        while True:
            hands, deck, starting_card = createGame(numDecks, humanCount, cpuCount)
            round_winner = runGame(
                hands, deck, starting_card, humanCount, cpuCount, startEffects
            )
            wins[round_winner] += 1

            round_points = [scoreHand(hand) for hand in hands]
            for player, points in enumerate(round_points):
                totals[player] += points

            print(f"\n{playerName(round_winner, humanCount)} won the round.")
            print("Scoreboard:")
            for player in range(playerCount):
                print(
                    f"  {playerName(player, humanCount)}: "
                    f"{round_points[player]} points this round, "
                    f"{totals[player]} total points, {wins[player]} round wins"
                )

            losing_players = [
                player for player, total in enumerate(totals)
                if total >= LOSING_SCORE
            ]
            match_over = len(losing_players) > 0
            if match_over:
                lowest_total = min(totals)
                match_winners = [
                    player for player, total in enumerate(totals)
                    if total == lowest_total
                ]
                names = ", ".join(
                    playerName(player, humanCount) for player in losing_players
                )
                winners = ", ".join(
                    playerName(player, humanCount) for player in match_winners
                )
                print(f"\nMatch over. {names} reached {LOSING_SCORE} points and lost.")
                print(f"{winners} won with the lowest total: {lowest_total}.")

            if match_over:
                choices = {"f": "fresh", "q": "quit"}
                prompt = "Choose: [f]resh game or [q]uit: "
            else:
                choices = {"c": "continue", "f": "fresh", "q": "quit"}
                prompt = "Choose: [c]ontinue with this setup, [f]resh game, or [q]uit: "

            while True:
                choice = input(prompt).strip().lower()
                if choice in choices:
                    action = choices[choice]
                    break
                print("Choose one of the listed options.")

            if action == "continue":
                continue
            if action == "fresh":
                break
            return

if __name__ == "__main__":
    main()
