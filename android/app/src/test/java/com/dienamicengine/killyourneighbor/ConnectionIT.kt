package com.dienamicengine.killyourneighbor

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.GlobalScope
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import org.junit.Assume.assumeNotNull
import org.junit.Assert.*
import org.junit.Test

/**
 * Talks to a real server. Skipped unless KYN_TEST_WS is set, e.g. start `python3 server/server.py` with KYN_PORT=8799
 * (NOT in dev mode, so the origin check is really applied) and run with KYN_TEST_WS=ws://127.0.0.1:8799/ws.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ConnectionIT {
    private val url: String? = System.getenv("KYN_TEST_WS")

    private fun json(vararg p: Pair<String, Any?>) = JSONObject(mapOf(*p))

    @Test fun createChatAndRejoinAfterADrop() = runBlocking {
        assumeNotNull(url)
        var session: Pair<String, String>? = null
        val conn = KynConnection(GlobalScope, url!!, KynConnection.DEFAULT_ORIGIN, reconnectMessage = {
            session?.let { json("t" to "rejoin", "code" to it.first, "token" to it.second) }
        })
        try {
            val helloWait = async(Dispatchers.Default) { withTimeout(8000) { conn.messages.first { it is ServerMessage.Hello } } }
            conn.connect(json("t" to "create", "name" to "Tester", "cpus" to 1))
            val hello = helloWait.await() as ServerMessage.Hello
            session = hello.code to hello.token
            assertTrue(hello.host)

            val chat = async(Dispatchers.Default) { withTimeout(8000) { conn.messages.first { it is ServerMessage.Chat } } }
            delay(200)
            assertTrue(conn.send(json("t" to "chat", "text" to "from the app")))
            assertEquals("from the app", (chat.await() as ServerMessage.Chat).message.text)

            // the line drops: the connection must slip back into the same room by itself
            val back = async(Dispatchers.Default) { withTimeout(15000) { conn.messages.first { it is ServerMessage.Hello } } }
            delay(200)
            conn.dropForTest()
            val again = back.await() as ServerMessage.Hello
            assertEquals(hello.code, again.code)
            assertTrue(again.host)
        } finally {
            conn.close()
        }
    }

    @Test fun aWrongOriginIsRefused() = runBlocking {
        assumeNotNull(url)
        val conn = KynConnection(GlobalScope, url!!, "https://evil.example", reconnectMessage = { null })
        try {
            conn.connect(json("t" to "create", "name" to "Nope"))
            delay(1500)
            assertFalse(conn.connected.value)
        } finally { conn.close() }
    }

    @Test fun myGamesListsALiveGameAndMarksAnEndedOneGone() = runBlocking {
        assumeNotNull(url)
        val conn = KynConnection(GlobalScope, url!!, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        try {
            val helloWait = async(Dispatchers.Default) { withTimeout(8000) { conn.messages.first { it is ServerMessage.Hello } } }
            conn.connect(json("t" to "create", "name" to "Lister", "cpus" to 1))
            val hello = helloWait.await() as ServerMessage.Hello
            val saved = listOf(SavedGame(hello.code, hello.token, "Lister", 0), SavedGame("ZZZZ", "nope", "Lister", 0))
            val out = GamesLookup(url!!).summaries(saved)!!
            assertEquals(2, out.size)
            assertFalse(out[0].gone)
            assertEquals("lobby", out[0].stage)
            assertTrue(out[0].host)
            assertTrue(out[1].gone)
        } finally { conn.close() }
    }

    @Test fun myGamesGivesNullWhenTheServerCannotBeReached() = runBlocking {
        assertNull(GamesLookup("ws://127.0.0.1:1/ws").summaries(listOf(SavedGame("AAAA", "t", "x", 0)), timeoutMs = 3000))
        assertEquals(emptyList<GameSummary>(), GamesLookup("ws://127.0.0.1:1/ws").summaries(emptyList()))
    }

    @Test fun profileLifecycleAgainstARealServer() = runBlocking {
        assumeNotNull(url)
        val api = ProfileApi(url!!)
        val made = (api.create("Tester") as ProfileResult.Ok).profile
        val me = SavedProfile(made.id, made.secret!!, made.name)
        assertEquals(0, made.stats.games)

        val opened = (api.open(me) as ProfileResult.Ok).profile
        assertNull(opened.secret)
        assertEquals("Tester", opened.name)

        assertTrue(api.openWith(me.id, "not-the-secret") is ProfileResult.Refused)
        assertEquals("Renamed", ((api.rename(me, "Renamed")) as ProfileResult.Ok).profile.name)
        assertEquals(ProfileResult.Deleted, api.delete(me))
        assertTrue(api.open(me) is ProfileResult.Refused)
    }

    @Test fun profileRequestsGiveOfflineWhenTheServerCannotBeReached() = runBlocking {
        assertEquals(ProfileResult.Offline, ProfileApi("ws://127.0.0.1:1/ws").create("x"))
    }

    @Test fun circlesAgainstARealServer() = runBlocking {
        assumeNotNull(url)
        val api = ProfileApi(url!!)
        fun saved(r: ProfileResult) = (r as ProfileResult.Ok).profile.let { SavedProfile(it.id, it.secret!!, it.name) }
        val ann = saved(api.create("Ann"))
        val bo = saved(api.create("Bo"))

        val made = (api.circleNew(ann, "House") as CircleResult.One).circle
        assertTrue(made.owner)
        val joined = (api.circleJoin(bo, made.code.lowercase()) as CircleResult.One).circle
        assertEquals(listOf("Ann", "Bo"), joined.board.map { it.name })
        assertFalse(joined.owner)
        assertEquals(1, (api.circles(bo) as CircleResult.Many).circles.size)
        assertEquals("Home", (api.circleRename(ann, made.id, "Home") as CircleResult.One).circle.name)
        assertTrue(api.circleRename(bo, made.id, "Mine") is CircleResult.Refused)
        assertEquals(1, (api.circleRemove(ann, made.id, bo.id) as CircleResult.One).circle.board.size)
        assertTrue(api.circleOpen(bo, made.id) is CircleResult.Refused)
        assertEquals(0, (api.circleLeave(ann, made.id) as CircleResult.Many).circles.size)
        api.delete(ann); api.delete(bo); Unit
    }

    @Test fun transferCodeMovesAProfileAgainstARealServer() = runBlocking {
        assumeNotNull(url)
        val api = ProfileApi(url!!)
        val made = (api.create("Ann") as ProfileResult.Ok).profile
        val me = SavedProfile(made.id, made.secret!!, made.name)
        val code = (api.handoffNew(me, emptyList()) as HandoffResult.Made).code
        assertTrue(code.profile)
        val got = (api.handoffClaim(code.code.lowercase()) as HandoffResult.Got).data
        assertEquals(me, got.profile)
        assertTrue(api.handoffClaim(code.code) is HandoffResult.Refused)            // one use only
        assertTrue(api.handoffNew(null, emptyList()) is HandoffResult.Refused)       // nothing to carry
        api.delete(me); Unit
    }

    @Test fun pushIsReportedUnavailableWhenTheServerHasNoKey() = runBlocking {
        assumeNotNull(url)
        val api = ProfileApi(url!!)
        assertEquals(PushResult.Unavailable, api.pushStatus())
        assertEquals(PushResult.Unavailable, api.pushRegister("ABCD", "tok", "d".repeat(40)))
    }

    @Test fun aTableScreenSeesTheLobbyAndTheGameButNoSeat() = runBlocking {
        assumeNotNull(url)
        val host = KynConnection(GlobalScope, url!!, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        val screen = KynConnection(GlobalScope, url, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        try {
            val helloWait = async(Dispatchers.Default) { withTimeout(8000) { host.messages.first { it is ServerMessage.Hello } } }
            host.connect(json("t" to "create", "name" to "Hosty", "cpus" to 1))
            val code = (helloWait.await() as ServerMessage.Hello).code

            val seen = async(Dispatchers.Default) { withTimeout(8000) { screen.messages.first { it is ServerMessage.Lobby } } }
            val watching = async(Dispatchers.Default) { withTimeout(8000) { screen.messages.first { it is ServerMessage.Watching } } }
            screen.connect(json("t" to "watch", "code" to code))
            watching.await()
            val lobby = (seen.await() as ServerMessage.Lobby).lobby
            assertEquals(code, lobby.code)
            assertNull(lobby.youSeat)
            assertFalse(lobby.youHost)
            assertEquals(listOf("Hosty"), lobby.players.map { it.name })

            val game = async(Dispatchers.Default) { withTimeout(8000) { screen.messages.first { it is ServerMessage.State } } }
            delay(200)
            assertTrue(host.send(json("t" to "start")))
            val state = (game.await() as ServerMessage.State).state
            assertNull(state.seat)                       // a table screen holds no seat
            assertEquals(2, state.names.size)
            assertEquals(2, state.view.handCounts.size)
            assertTrue(state.view.hand.isEmpty())        // and is never shown a hand
            assertFalse(state.host)
        } finally { host.close(); screen.close() }
    }

    @Test fun watchingAGameThatDoesNotExistIsAnError() = runBlocking {
        assumeNotNull(url)
        val screen = KynConnection(GlobalScope, url!!, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        try {
            val err = async(Dispatchers.Default) { withTimeout(8000) { screen.messages.first { it is ServerMessage.Error } } }
            screen.connect(json("t" to "watch", "code" to "NOPE99"))
            assertTrue((err.await() as ServerMessage.Error).msg.isNotBlank())
        } finally { screen.close() }
    }

    @Test fun theServerAcceptsEveryReactionTheAppOffers() = runBlocking {
        assumeNotNull(url)
        val host = KynConnection(GlobalScope, url!!, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        val guest = KynConnection(GlobalScope, url, KynConnection.DEFAULT_ORIGIN, reconnectMessage = { null })
        try {
            val helloWait = async(Dispatchers.Default) { withTimeout(8000) { host.messages.first { it is ServerMessage.Hello } } }
            host.connect(json("t" to "create", "name" to "Hosty", "cpus" to 0))
            val code = (helloWait.await() as ServerMessage.Hello).code
            val guestIn = async(Dispatchers.Default) { withTimeout(8000) { guest.messages.first { it is ServerMessage.Hello } } }
            guest.connect(json("t" to "join", "code" to code, "name" to "Guesty"))
            guestIn.await()
            delay(300)
            // the server allows a short burst per player, so share the list between the two of them
            val half = Emotes.ALL.size / 2
            for ((conn, ids) in listOf(host to Emotes.ALL.take(half), guest to Emotes.ALL.drop(half))) {
                for (e in ids) {
                    val seen = async(Dispatchers.Default) { withTimeout(8000) { host.messages.first { it is ServerMessage.EmoteSeen || it is ServerMessage.Error } } }
                    delay(100)
                    assertTrue(conn.send(json("t" to "emote", "emote" to e.id)))
                    val m = seen.await()
                    assertTrue("${e.id} was refused: $m", m is ServerMessage.EmoteSeen && m.emote == e.id)
                }
            }
        } finally { host.close(); guest.close() }
    }
}
