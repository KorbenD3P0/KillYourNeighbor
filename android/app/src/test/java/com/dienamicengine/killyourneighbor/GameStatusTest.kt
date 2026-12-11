package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

class GameStatusTest {
    private fun g(stage: String = "round", yourTurn: Boolean = false, turnName: String? = "Bo", total: Int? = 120, wins: Int? = 2) =
        GameSummary("ABCD", stage = stage, round = 3, names = listOf("Ann", "Bo", "CPU 1"), seat = 0, yourTurn = yourTurn,
            turnName = turnName, total = total, wins = wins, losingScore = 300)

    @Test fun statusSaysWhoWeAreWaitingOn() {
        assertEquals("Your turn", g(yourTurn = true).statusText())
        assertEquals("Waiting on Bo", g().statusText())
        assertEquals("Waiting to start", g("lobby", turnName = null).statusText())
        assertEquals("Round over", g("round_over", turnName = null).statusText())
        assertEquals("Match over", g("match_over", turnName = null).statusText())
        assertEquals("Checking…", (null as GameSummary?).statusText())
        assertEquals("Ended", GameSummary("ABCD", gone = true).statusText())
    }

    @Test fun scoreLine() {
        assertEquals("Round 3 · you 120/300 · 2 wins", g().scoreText())
        assertEquals("Round 3 · you 120/300", g(wins = 0).scoreText())
        assertEquals("Round 3 · you 120/300 · 1 win", g(wins = 1).scoreText())
        assertEquals("3 in the lobby", g("lobby").scoreText())
    }

    @Test fun gamesWaitingOnYouComeFirstAndOthersKeepTheirOrder() {
        fun row(c: String, s: GameSummary?) = GameRow(SavedGame(c, "t", "Ann", 0), s)
        val rows = listOf(row("A", g()), row("B", null), row("C", g(yourTurn = true)), row("D", g(yourTurn = true)), row("E", g()))
        assertEquals(listOf("C", "D", "A", "B", "E"), rows.byUrgency().map { it.saved.code })
    }
}
