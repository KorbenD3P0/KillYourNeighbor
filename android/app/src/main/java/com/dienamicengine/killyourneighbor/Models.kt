package com.dienamicengine.killyourneighbor

import org.json.JSONArray
import org.json.JSONObject

/** A playing card as the server sends it: ["7","Hearts"], or ["Joker","none"]. */
data class Card(val face: String, val suit: String) {
    val isJoker get() = face == "Joker"
    val isRed get() = suit == "Hearts" || suit == "Diamonds"
    val label get() = if (isJoker) "Joker" else "$face of $suit"
    val suitSymbol get() = when (suit) { "Hearts" -> "♥"; "Diamonds" -> "♦"; "Clubs" -> "♣"; "Spades" -> "♠"; else -> "★" }

    companion object {
        fun from(a: JSONArray) = Card(a.getString(0), a.optString(1, "none"))
    }
}

private fun JSONObject.strOrNull(k: String): String? = if (isNull(k)) null else optString(k)
private fun JSONObject.intOrNull(k: String): Int? = if (isNull(k) || !has(k)) null else optInt(k)
private fun JSONArray.ints(): List<Int> = List(length()) { getInt(it) }
private fun JSONArray.strings(): List<String> = List(length()) { getString(it) }
private fun JSONArray.bools(): List<Boolean> = List(length()) { getBoolean(it) }
private fun JSONObject.intList(k: String): List<Int> = optJSONArray(k)?.ints() ?: emptyList()

/** One thing that happened at the table (public facts only: other players' drawn cards are never in here). */
data class GameEvent(
    val kind: String, val seat: Int?, val target: Int?, val count: Int, val face: String?,
    val reason: String?, val ok: Boolean, val bad: Boolean, val free: Boolean,
) {
    companion object {
        fun from(o: JSONObject) = GameEvent(
            kind = o.getString("kind"), seat = o.intOrNull("seat"), target = o.intOrNull("target"),
            count = o.optInt("count", 0), face = o.strOrNull("face"), reason = o.strOrNull("reason"),
            ok = o.optBoolean("ok", false), bad = o.optBoolean("bad", false), free = o.optBoolean("free", false),
        )
    }
}

/** What this seat (or a table screen) is allowed to know about the round. */
data class GameView(
    val seat: Int?, val phase: String, val turn: Int, val direction: Int, val top: Card, val currentSuit: String,
    val pendingDraw: Int, val penaltyFace: String, val handCounts: List<Int>, val deckCount: Int,
    val winner: Int?, val calledOut: List<Int>, val hand: List<Card>, val legal: Set<Int>, val legalSuits: List<String>,
    val knocked: List<Int> = emptyList(),
) {
    companion object {
        fun from(o: JSONObject): GameView {
            val hand = o.optJSONArray("hand")?.let { a -> List(a.length()) { Card.from(a.getJSONArray(it)) } } ?: emptyList()
            return GameView(
                seat = o.intOrNull("seat"), phase = o.getString("phase"), turn = o.getInt("turn"),
                direction = o.getInt("direction"), top = Card.from(o.getJSONArray("top")),
                currentSuit = o.optString("currentSuit", "none"), pendingDraw = o.optInt("pendingDraw", 0),
                penaltyFace = o.optString("penaltyFace", ""), handCounts = o.getJSONArray("handCounts").ints(),
                deckCount = o.optInt("deckCount", 0), winner = o.intOrNull("winner"),
                calledOut = o.intList("calledOut"), hand = hand, legal = o.intList("legal").toSet(),
                legalSuits = o.optJSONArray("legalSuits")?.strings() ?: emptyList(),
                knocked = o.intList("knocked"),
            )
        }
    }
}

/** A full game update ("state"). */
data class GameState(
    val stage: String, val code: String, val round: Int, val view: GameView, val names: List<String>,
    val cpu: List<Boolean>, val connected: List<Boolean>, val totals: List<Int>, val wins: List<Int>,
    val losingScore: Int, val startEffects: Boolean, val decks: Int, val roundPoints: List<Int>?,
    val losers: List<Int>, val matchWinners: List<Int>, val mode: String, val turnLimit: Int,
    val turnSecondsLeft: Int?, val open: List<Int>, val events: List<GameEvent>, val lines: List<String>,
    val host: Boolean, val chatOff: Boolean, val youMuted: Boolean, val muted: List<Int>,
    val invites: Map<Int, String>, val shareKey: String?, val takeovers: Map<Int, String>,
) {
    val seat get() = view.seat
    val playing get() = stage == "round"
    val slow get() = mode == "slow"
    val myTurn get() = seat != null && playing && view.turn == seat

    companion object {
        private fun keyed(o: JSONObject?): Map<Int, String> =
            o?.keys()?.asSequence()?.associate { it.toInt() to o.getString(it) } ?: emptyMap()

        fun from(o: JSONObject): GameState {
            val events = o.optJSONArray("events")?.let { a -> List(a.length()) { GameEvent.from(a.getJSONObject(it)) } } ?: emptyList()
            return GameState(
                stage = o.getString("stage"), code = o.getString("code"), round = o.optInt("round", 1),
                view = GameView.from(o.getJSONObject("view")), names = o.getJSONArray("names").strings(),
                cpu = o.getJSONArray("cpu").bools(), connected = o.getJSONArray("connected").bools(),
                totals = o.getJSONArray("totals").ints(), wins = o.getJSONArray("wins").ints(),
                losingScore = o.optInt("losingScore", 300), startEffects = o.optBoolean("startEffects", true),
                decks = o.optInt("decks", 1), roundPoints = o.optJSONArray("roundPoints")?.ints(),
                losers = o.intList("losers"), matchWinners = o.intList("matchWinners"),
                mode = o.optString("mode", "live"), turnLimit = o.optInt("turnLimit", 0),
                turnSecondsLeft = o.intOrNull("turnSecondsLeft"), open = o.intList("open"), events = events,
                lines = o.optJSONArray("lines")?.strings() ?: emptyList(), host = o.optBoolean("host", false),
                chatOff = o.optBoolean("chatOff", false), youMuted = o.optBoolean("youMuted", false),
                muted = o.intList("muted"), invites = keyed(o.optJSONObject("invites")),
                shareKey = o.strOrNull("shareKey"), takeovers = keyed(o.optJSONObject("takeovers")),
            )
        }
    }
}

data class LobbyPlayer(val seat: Int, val name: String, val host: Boolean, val connected: Boolean, val muted: Boolean)

data class LobbyState(
    val code: String, val players: List<LobbyPlayer>, val cpus: Int, val startEffects: Boolean,
    val losingScore: Int, val decks: Int, val minPlayers: Int, val maxPlayers: Int,
    val youSeat: Int?, val youHost: Boolean, val chatOff: Boolean, val youMuted: Boolean,
) {
    companion object {
        fun from(o: JSONObject): LobbyState {
            val ps = o.getJSONArray("players")
            val you = o.optJSONObject("you")
            return LobbyState(
                code = o.getString("code"),
                players = List(ps.length()) {
                    val p = ps.getJSONObject(it)
                    LobbyPlayer(p.getInt("seat"), p.getString("name"), p.optBoolean("host"), p.optBoolean("connected", true), p.optBoolean("muted"))
                },
                cpus = o.optInt("cpus"), startEffects = o.optBoolean("startEffects", true),
                losingScore = o.optInt("losingScore", 300), decks = o.optInt("decks", 1),
                minPlayers = o.optInt("minPlayers", 2), maxPlayers = o.optInt("maxPlayers", 6),
                youSeat = you?.intOrNull("seat"), youHost = you?.optBoolean("host") ?: false,
                chatOff = o.optBoolean("chatOff"), youMuted = o.optBoolean("youMuted"),
            )
        }
    }
}

data class ChatMessage(val name: String, val seat: Int?, val text: String, val ts: Long, val system: Boolean) {
    companion object {
        fun from(o: JSONObject) = ChatMessage(
            o.optString("name"), o.intOrNull("seat"), o.optString("text"), o.optLong("ts"), o.optBoolean("system"),
        )
    }
}

/** One line of the "My games" list, as the server describes a game we hold a seat in. [gone] means it has ended. */
data class GameSummary(
    val code: String, val gone: Boolean = false, val stage: String = "", val mode: String = "", val round: Int = 0,
    val names: List<String> = emptyList(), val seat: Int? = null, val host: Boolean = false,
    val yourTurn: Boolean = false, val turnName: String? = null, val turnSecondsLeft: Int? = null,
    val total: Int? = null, val wins: Int? = null, val losingScore: Int = 0, val online: Int = 0,
) {
    val slow get() = mode == "slow"

    companion object {
        fun from(o: JSONObject): GameSummary {
            val code = o.getString("code")
            if (o.optBoolean("gone")) return GameSummary(code, gone = true)
            return GameSummary(
                code, false, o.optString("stage"), o.optString("mode"), o.optInt("round"),
                o.optJSONArray("names")?.let { a -> List(a.length()) { a.getString(it) } } ?: emptyList(),
                o.intOrNull("seat"), o.optBoolean("host"), o.optBoolean("yourTurn"),
                if (o.isNull("turnName")) null else o.optString("turnName"), o.intOrNull("turnSecondsLeft"),
                o.intOrNull("total"), o.intOrNull("wins"), o.optInt("losingScore"), o.optInt("online"),
            )
        }
    }
}

/** Totals for a profile, worked out by the server from its finished matches. */
data class ProfileStats(val games: Int, val won: Int, val lost: Int, val roundsWon: Int, val bestWinningScore: Int?, val roundsPlayed: Int? = null) {
    companion object {
        fun from(o: JSONObject) = ProfileStats(o.optInt("games"), o.optInt("won"), o.optInt("lost"), o.optInt("roundsWon"), o.intOrNull("bestWinningScore"), o.intOrNull("roundsPlayed"))
    }
}

/** One achievement: [progress] of [goal], and [earned] (seconds since 1970) once [done]. Worked out by the server from finished matches. */
data class Achievement(val id: String, val name: String, val text: String, val goal: Int, val progress: Int, val done: Boolean, val earned: Double?) {
    companion object {
        fun from(o: JSONObject) = Achievement(o.getString("id"), o.optString("name"), o.optString("text"), o.optInt("goal", 1),
            o.optInt("progress"), o.optBoolean("done"), if (o.isNull("earned")) null else o.optDouble("earned"))
    }
}

data class HandoffGame(val code: String, val token: String, val name: String)

/** One circle in the list of circles a profile is in. */
data class CircleSummary(val id: Int, val name: String, val code: String, val owner: Boolean, val members: Int) {
    companion object {
        fun from(o: JSONObject) = CircleSummary(o.getInt("id"), o.optString("name"), o.optString("code"), o.optBoolean("owner"), o.optInt("members"))
    }
}

/** One member's line on a circle's leaderboard. [id] is the member's public profile id, used by the owner to remove them. */
data class BoardRow(
    val id: String, val name: String, val you: Boolean, val owner: Boolean, val rank: Int,
    val games: Int, val won: Int, val lost: Int, val roundsWon: Int, val bestWinningScore: Int?,
) {
    companion object {
        fun from(o: JSONObject) = BoardRow(
            o.getString("id"), o.optString("name"), o.optBoolean("you"), o.optBoolean("owner"), o.optInt("rank"),
            o.optInt("games"), o.optInt("won"), o.optInt("lost"), o.optInt("roundsWon"), o.intOrNull("bestWinningScore"))
    }
}

data class HistoryOther(val name: String, val cpu: Boolean, val total: Int, val won: Boolean)

/** One finished match in a profile's history: [total] and [roundWins] are this profile's own. */
data class HistoryGame(
    val id: Int, val code: String, val endedSeconds: Double, val mode: String, val rounds: Int, val losingScore: Int,
    val total: Int, val roundWins: Int, val won: Boolean, val others: List<HistoryOther>,
) {
    companion object {
        fun from(o: JSONObject) = HistoryGame(
            o.getInt("id"), o.optString("code"), o.optDouble("ended"), o.optString("mode"), o.optInt("rounds"), o.optInt("losingScore"),
            o.optInt("total"), o.optInt("roundWins"), o.optBoolean("won"),
            o.optJSONArray("others")?.let { a -> List(a.length()) { i -> a.getJSONObject(i).let { x -> HistoryOther(x.optString("name"), x.optBoolean("cpu"), x.optInt("total"), x.optBoolean("won")) } } } ?: emptyList(),
        )
    }
}

/** Everything the server can say, parsed. */
sealed interface ServerMessage {
    data class Hello(val code: String, val token: String, val seat: Int?, val host: Boolean, val name: String) : ServerMessage
    data class Lobby(val lobby: LobbyState) : ServerMessage
    data class State(val state: GameState) : ServerMessage
    data class Chat(val message: ChatMessage) : ServerMessage
    data class ChatLog(val messages: List<ChatMessage>) : ServerMessage
    data class Games(val games: List<GameSummary>) : ServerMessage
    /** [secret] is present only in the reply to profile_new. */
    data class Profile(val id: String, val name: String, val secret: String?, val stats: ProfileStats, val history: List<HistoryGame>,
                   val achievements: List<Achievement> = emptyList()) : ServerMessage
    /** Whether the server can send phone notifications at all. */
    data class PushStatus(val enabled: Boolean) : ServerMessage
    data class PushRegistered(val code: String) : ServerMessage
    data class PushUnregistered(val code: String) : ServerMessage
    /** A transfer code to type on the other device; [profile] and [games] say what it carries. */
    data class Handoff(val code: String, val expiresSeconds: Int, val profile: Boolean, val games: Int) : ServerMessage
    /** What a transfer code unlocked. These are logins: keep them private. */
    data class HandoffData(val profile: SavedProfile?, val games: List<HandoffGame>) : ServerMessage
    data class Circles(val circles: List<CircleSummary>) : ServerMessage
    data class Circle(val id: Int, val name: String, val code: String, val owner: Boolean, val board: List<BoardRow>) : ServerMessage
    data class Bound(val id: String, val name: String) : ServerMessage
    data object ProfileDeleted : ServerMessage
    data class Error(val msg: String) : ServerMessage
    data class Kicked(val msg: String) : ServerMessage
    data class Closed(val msg: String) : ServerMessage
    data object Left : ServerMessage
    data object Replaced : ServerMessage
    data object Watching : ServerMessage
    data class EmoteSeen(val seat: Int?, val name: String, val emote: String) : ServerMessage
    data object Pong : ServerMessage
    data object Unknown : ServerMessage

    companion object {
        fun parse(text: String): ServerMessage {
            val o = JSONObject(text)
            return when (o.getString("t")) {
                "hello" -> Hello(o.getString("code"), o.getString("token"), o.intOrNull("seat"), o.optBoolean("host"), o.optString("name"))
                "lobby" -> Lobby(LobbyState.from(o))
                "state" -> State(GameState.from(o))
                "chat" -> Chat(ChatMessage.from(o))
                "chatlog" -> ChatLog(o.optJSONArray("messages")?.let { a -> List(a.length()) { ChatMessage.from(a.getJSONObject(it)) } } ?: emptyList())
                "games" -> Games(o.optJSONArray("games")?.let { a -> List(a.length()) { GameSummary.from(a.getJSONObject(it)) } } ?: emptyList())
                "profile" -> Profile(
                    o.getString("id"), o.optString("name"), if (o.has("secret")) o.getString("secret") else null,
                    ProfileStats.from(o.getJSONObject("stats")),
                    o.optJSONArray("history")?.let { a -> List(a.length()) { HistoryGame.from(a.getJSONObject(it)) } } ?: emptyList(),
                    o.optJSONArray("achievements")?.let { a -> List(a.length()) { Achievement.from(a.getJSONObject(it)) } } ?: emptyList())
                "push_status" -> PushStatus(o.optBoolean("enabled"))
                "push_registered" -> PushRegistered(o.optString("code"))
                "push_unregistered" -> PushUnregistered(o.optString("code"))
                "handoff" -> Handoff(o.getString("code"), o.optInt("expires"), o.optBoolean("profile"), o.optInt("games"))
                "handoff_data" -> HandoffData(
                    o.optJSONObject("profile")?.let { SavedProfile(it.getString("id"), it.getString("secret"), it.optString("name")) },
                    o.optJSONArray("games")?.let { a -> List(a.length()) { a.getJSONObject(it).let { g -> HandoffGame(g.getString("code"), g.getString("token"), g.optString("name")) } } } ?: emptyList())
                "circles" -> Circles(o.optJSONArray("circles")?.let { a -> List(a.length()) { CircleSummary.from(a.getJSONObject(it)) } } ?: emptyList())
                "circle" -> Circle(o.getInt("id"), o.optString("name"), o.optString("code"), o.optBoolean("owner"),
                    o.optJSONArray("board")?.let { a -> List(a.length()) { BoardRow.from(a.getJSONObject(it)) } } ?: emptyList())
                "bound" -> Bound(o.getString("id"), o.optString("name"))
                "profile_deleted" -> ProfileDeleted
                "error" -> Error(o.optString("msg", "Something went wrong."))
                "kicked" -> Kicked(o.optString("msg", "You were removed from the game."))
                "closed" -> Closed(o.optString("msg", "The game ended."))
                "left" -> Left
                "replaced" -> Replaced
                "watching" -> Watching
                "emote" -> EmoteSeen(o.intOrNull("seat"), o.optString("name"), o.optString("emote"))
                "pong" -> Pong
                else -> Unknown
            }
        }
    }
}
