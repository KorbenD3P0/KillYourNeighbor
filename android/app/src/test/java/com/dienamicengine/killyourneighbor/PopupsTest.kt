package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test
import kotlin.random.Random

/** The same cases the website's popups.js is checked against, so the two stay in step. */
class PopupsTest {
    private val names = listOf("Ann", "Bo", "Cy")
    private val rnd = Random(1)

    private fun ev(kind: String, seat: Int? = null, target: Int? = null, count: Int = 0, face: String? = null,
                   reason: String? = null, ok: Boolean = false, bad: Boolean = false, free: Boolean = false) =
        GameEvent(kind, seat, target, count, face, reason, ok, bad, free)

    private fun state(events: List<GameEvent>, turn: Int = 1, direction: Int = 1, pending: Int = 0, face: String = "") =
        GameState(
            stage = "round", code = "ABCD", round = 1,
            view = GameView(0, "play", turn, direction, Card("7", "Hearts"), "Hearts", pending, face, listOf(7, 7, 7), 20, null,
                emptyList(), emptyList(), emptySet(), emptyList()),
            names = names, cpu = listOf(false, false, false), connected = listOf(true, true, true), totals = listOf(0, 0, 0),
            wins = listOf(0, 0, 0), losingScore = 300, startEffects = true, decks = 1, roundPoints = null, losers = emptyList(),
            matchWinners = emptyList(), mode = "live", turnLimit = 0, turnSecondsLeft = null, open = emptyList(), events = events,
            lines = emptyList(), host = false, chatOff = false, youMuted = false, muted = emptyList(), invites = emptyMap(),
            shareKey = null, takeovers = emptyMap(),
        )

    private fun build(s: GameState, me: Int?) = Popups.build(s, me, rnd)
    private fun play(seat: Int) = ev("play", seat = seat)

    @Test fun owed() {
        val p = build(state(listOf(play(0), ev("penalty", count = 2, face = "2")), pending = 2, face = "2"), 2)
        assertEquals(listOf(PopupKind.OWED), p.map { it.kind })
        assertEquals("+2!", p[0].title)
        assertTrue(p[0].text.startsWith("Bo must stack"))
    }

    @Test fun owedToMe() {
        val p = build(state(listOf(play(0), ev("penalty", count = 4, face = "2")), turn = 2, pending = 4, face = "2"), 2)
        assertTrue(p[0].text.startsWith("You must stack"))
    }

    @Test fun forcedDrawReplacesTheOwedPopup() {
        val p = build(state(listOf(play(0), ev("penalty", count = 5, face = "Joker"), ev("draw", seat = 1, count = 5)), turn = 2), null)
        assertEquals(listOf(PopupKind.PENALTY), p.map { it.kind })
        assertEquals("Bo eats 5!", p[0].title)
    }

    @Test fun eatMe() = assertEquals("You eat 3!", build(state(listOf(ev("draw", seat = 2, count = 3))), 2)[0].title)

    @Test fun quietEvents() {
        assertTrue(build(state(listOf(ev("draw", seat = 1, count = 1))), 0).isEmpty())
        assertTrue(build(state(listOf(ev("knock", seat = 1))), 0).isEmpty())
    }

    @Test fun falseKnockAndFreePass() {
        val pen = build(state(listOf(ev("knock", seat = 1, bad = true, free = false), ev("draw", seat = 1, count = 1, reason = "false_knock"))), 0)
        assertEquals(listOf(PopupKind.PENALTY), pen.map { it.kind })
        assertTrue(pen[0].title.startsWith("Knocked too soon"))
        assertEquals(listOf(PopupKind.FREE), build(state(listOf(ev("knock", seat = 1, bad = true, free = true))), 0).map { it.kind })
    }

    @Test fun skippedAfterKnocking() {
        val p = build(state(listOf(ev("skip_draw", seat = 2))), 2)
        assertEquals("Must draw!", p[0].title)
        assertTrue(p[0].text.contains("Your next turn"))
    }

    @Test fun callouts() {
        val busted = build(state(listOf(ev("callout", seat = 0, target = 1, ok = true))), 2)
        assertEquals(PopupKind.BUSTED, busted[0].kind)
        assertTrue(busted[0].text.startsWith("Bo forgot to knock and Ann caught"))
        assertTrue(build(state(listOf(ev("callout", seat = 0, target = 2, ok = true))), 2)[0].text.contains("Your next turn"))
        assertEquals(PopupKind.FREE, build(state(listOf(ev("callout", seat = 0, target = 1, ok = false, free = true))), 2)[0].kind)
        val wrong = build(state(listOf(ev("callout", seat = 0, target = 1), ev("draw", seat = 0, count = 1, reason = "false_callout"))), 0)
        assertTrue(wrong[0].text.startsWith("You called"))
    }

    @Test fun skipsAndReverses() {
        assertTrue(build(state(listOf(play(0), ev("skip")), turn = 2), 1)[0].text.startsWith("You lose"))
        assertTrue(build(state(listOf(play(0), ev("skip")), direction = -1), null)[0].text.startsWith("Cy loses"))
        assertEquals(PopupKind.REVERSE, build(state(listOf(play(0), ev("reverse"))), null)[0].kind)
    }

    @Test fun roundStarts() {
        val start = ev("start")
        assertTrue(build(state(listOf(start), turn = 0, pending = 2, face = "2"), 1)[0].text.startsWith("Ann starts"))
        assertTrue(build(state(listOf(start, ev("start_skip", seat = 0, face = "4"))), 0)[0].text.startsWith("You lose the first"))
    }

    @Test fun replayIsQuietAndOutputIsCapped() {
        assertTrue(build(state(listOf(ev("start"), play(0), ev("penalty", count = 4, face = "2")), pending = 4), 0).isEmpty())
        assertEquals(3, build(state(List(5) { ev("draw", seat = 0, count = 2) }), 0).size)
    }
}
