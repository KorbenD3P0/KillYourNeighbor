package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

/** Parses messages captured from a real server (src/test/resources), so a protocol change shows up here. */
class ModelsTest {
    private fun fixture(name: String) = javaClass.getResource("/$name.json")!!.readText()

    @Test fun hello() {
        val m = ServerMessage.parse(fixture("hello")) as ServerMessage.Hello
        assertEquals(4, m.code.length)
        assertTrue(m.host)
        assertEquals("Ann", m.name)
        assertTrue(m.token.length > 10)
    }

    @Test fun lobby() {
        val m = (ServerMessage.parse(fixture("lobby")) as ServerMessage.Lobby).lobby
        assertEquals(1, m.players.size)
        assertEquals(0, m.cpus)           // the first lobby message comes before the CPU setting is applied
        assertTrue(m.youHost)
        assertEquals(6, m.maxPlayers)
    }

    @Test fun hostState() {
        val s = (ServerMessage.parse(fixture("state_host")) as ServerMessage.State).state
        assertEquals("round", s.stage)
        assertEquals(4, s.names.size)
        assertEquals(7, s.view.hand.size)
        assertEquals(0, s.seat)
        assertTrue(s.host)
        assertEquals(setOf(3), s.takeovers.keys)          // the CPU's seat has a takeover link, for the host only
        assertTrue(s.events.any { it.kind == "start" })
        assertFalse(s.chatOff)
    }

    @Test fun guestStateHasNoHostSecrets() {
        val s = (ServerMessage.parse(fixture("state_guest")) as ServerMessage.State).state
        assertFalse(s.host)
        assertTrue(s.takeovers.isEmpty())
        assertTrue(s.invites.isEmpty())
        assertEquals(1, s.seat)
        assertNotEquals(fixture("state_host"), fixture("state_guest"))
    }

    @Test fun legalMovesOnlyOnYourTurn() {
        val s = (ServerMessage.parse(fixture("state_guest")) as ServerMessage.State).state
        if (!s.myTurn) assertTrue(s.view.legal.isEmpty())
    }

    @Test fun chatAndLog() {
        val c = (ServerMessage.parse(fixture("chat")) as ServerMessage.Chat).message
        assertEquals("hi there", c.text)
        assertEquals("Ann", c.name)
        val log = (ServerMessage.parse(fixture("chatlog")) as ServerMessage.ChatLog).messages
        assertEquals(listOf("hi there"), log.map { it.text })
    }

    @Test fun errorsAndUnknowns() {
        assertTrue(ServerMessage.parse(fixture("error")) is ServerMessage.Error)
        assertTrue(ServerMessage.parse("""{"t":"somethingNew"}""") is ServerMessage.Unknown)
        assertEquals(ServerMessage.Left, ServerMessage.parse("""{"t":"left"}"""))
    }

    @Test fun cards() {
        assertEquals("7 of Hearts", Card("7", "Hearts").label)
        assertTrue(Card("Joker", "none").isJoker)
        assertTrue(Card("A", "Diamonds").isRed)
        assertFalse(Card("A", "Spades").isRed)
    }

    @Test fun gamesList() {
        val m = ServerMessage.parse(fixture("games")) as ServerMessage.Games
        val (live, ended) = m.games
        assertFalse(live.gone)
        assertEquals("round", live.stage)
        assertTrue(live.slow)
        assertEquals(listOf("Ann", "Seat 2", "CPU 1"), live.names)
        assertEquals(0, live.seat)
        assertTrue(live.host)
        assertFalse(live.yourTurn)
        assertEquals("Seat 2", live.turnName)
        assertNull(live.turnSecondsLeft)
        assertEquals(0, live.total)
        assertTrue(ended.gone)
        assertEquals("ZZZZ", ended.code)
    }

    @Test fun newProfileCarriesItsSecretOnce() {
        val m = ServerMessage.parse(fixture("profile_new")) as ServerMessage.Profile
        assertEquals(8, m.id.length)
        assertEquals("Ann", m.name)
        assertTrue(m.secret!!.length > 20)
        assertEquals(0, m.stats.games)
        assertNull(m.stats.bestWinningScore)
        assertTrue(m.history.isEmpty())
    }

    @Test fun anEmoteIsParsedWithItsSeatOrWithoutOne() {
        val seated = ServerMessage.parse("""{"t":"emote","seat":1,"name":"Bo","emote":"clap"}""") as ServerMessage.EmoteSeen
        assertEquals(Triple(1, "Bo", "clap"), Triple(seated.seat, seated.name, seated.emote))
        val lobby = ServerMessage.parse("""{"t":"emote","seat":null,"name":"Bo","emote":"fire"}""") as ServerMessage.EmoteSeen
        assertNull(lobby.seat)
    }

    @Test fun everyEmoteHasADistinctIdAnIconAndWords() {
        assertEquals(Emotes.ALL.size, Emotes.ALL.map { it.id }.toSet().size)
        assertTrue(Emotes.ALL.all { it.icon.isNotBlank() && it.label.isNotBlank() })
        assertEquals("Nice one", Emotes.find("clap")?.label)
        assertNull(Emotes.find("nope"))
    }

    @Test fun openedProfileCarriesItsAchievements() {
        val list = (ServerMessage.parse(fixture("profile_get")) as ServerMessage.Profile).achievements
        assertEquals(10, list.size)
        val first = list.first()
        assertEquals("first_match", first.id)
        assertTrue(first.done)
        assertNotNull(first.earned)
        val win = list.first { it.id == "first_win" }
        assertFalse(win.done)
        assertNull(win.earned)
        assertEquals(0, win.progress)
    }

    @Test fun aProfileReplyWithoutAchievementsStillParses() {
        val m = ServerMessage.parse("""{"t":"profile","id":"X","name":"A","stats":{"games":0,"won":0,"lost":0,"roundsWon":0,"bestWinningScore":null},"history":[]}""") as ServerMessage.Profile
        assertTrue(m.achievements.isEmpty())
    }

    @Test fun roundsPlayedIsReadWhenTheServerSendsIt() {
        val m = ServerMessage.parse("""{"t":"profile","id":"X","name":"A","stats":{"games":0,"won":0,"lost":0,"roundsPlayed":7,"roundsWon":3,"bestWinningScore":null},"history":[]}""") as ServerMessage.Profile
        assertEquals(7, m.stats.roundsPlayed)
        assertEquals(3, m.stats.roundsWon)
    }

    @Test fun roundsPlayedIsUnknownFromAnOlderServer() {
        val m = ServerMessage.parse("""{"t":"profile","id":"X","name":"A","stats":{"games":0,"won":0,"lost":0,"roundsWon":0,"bestWinningScore":null},"history":[]}""") as ServerMessage.Profile
        assertNull(m.stats.roundsPlayed)
    }

    @Test fun openedProfileHasStatsAndHistoryButNoSecret() {
        val m = ServerMessage.parse(fixture("profile_get")) as ServerMessage.Profile
        assertNull(m.secret)
        assertEquals(1, m.stats.games)
        assertEquals(1, m.stats.lost)
        val g = m.history.single()
        assertFalse(g.won)
        assertEquals(50, g.losingScore)
        assertEquals(listOf("CPU 1", "CPU 2"), g.others.map { it.name })
        assertTrue(g.others.all { it.cpu })
        assertTrue(g.others.first().won)
    }

    @Test fun deletedAndBound() {
        assertEquals(ServerMessage.ProfileDeleted, ServerMessage.parse("""{"t":"profile_deleted"}"""))
        assertEquals(ServerMessage.Bound("ABCD2345", "Ann"), ServerMessage.parse("""{"t":"bound","id":"ABCD2345","name":"Ann"}"""))
    }

    @Test fun circleListParses() {
        val m = ServerMessage.parse(fixture("circles")) as ServerMessage.Circles
        assertEquals(listOf(CircleSummary(1, "House", m.circles[0].code, true, 2)), m.circles)
        assertEquals(6, m.circles[0].code.length)
    }

    @Test fun circleBoardParses() {
        val m = ServerMessage.parse(fixture("circle")) as ServerMessage.Circle
        assertEquals("House", m.name)
        assertTrue(m.owner)
        assertEquals(listOf("Ann", "Bo"), m.board.map { it.name })
        assertEquals(listOf(true, false), m.board.map { it.you })
        assertEquals(listOf(1, 1), m.board.map { it.rank })
        assertNull(m.board[0].bestWinningScore)
        assertEquals(8, m.board[0].id.length)
    }

    @Test fun transferCodeParses() {
        val m = ServerMessage.parse(fixture("handoff")) as ServerMessage.Handoff
        assertEquals(8, m.code.length)
        assertEquals(600, m.expiresSeconds)
        assertTrue(m.profile)
        assertEquals(1, m.games)
    }

    @Test fun transferredLoginsParse() {
        val m = ServerMessage.parse(fixture("handoff_data")) as ServerMessage.HandoffData
        assertEquals(SavedProfile("8QQ75LT4", "SECRET-REDACTED-FOR-FIXTURE", "Ann"), m.profile)
        assertEquals(listOf(HandoffGame("KTFK", "tok-fixture", "Ann")), m.games)
    }

    @Test fun transferredLoginsWithNoProfileOrGames() {
        val m = ServerMessage.parse("""{"t":"handoff_data","profile":null,"games":[]}""") as ServerMessage.HandoffData
        assertNull(m.profile)
        assertTrue(m.games.isEmpty())
    }

    @Test fun pushRepliesParse() {
        assertEquals(ServerMessage.PushStatus(true), ServerMessage.parse("""{"t":"push_status","enabled":true}"""))
        assertEquals(ServerMessage.PushStatus(false), ServerMessage.parse("""{"t":"push_status","enabled":false}"""))
        assertEquals(ServerMessage.PushRegistered("ABCD"), ServerMessage.parse("""{"t":"push_registered","code":"ABCD"}"""))
        assertEquals(ServerMessage.PushUnregistered("ABCD"), ServerMessage.parse("""{"t":"push_unregistered","code":"ABCD"}"""))
    }
}
