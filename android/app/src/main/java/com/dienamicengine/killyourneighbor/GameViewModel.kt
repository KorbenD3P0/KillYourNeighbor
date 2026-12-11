package com.dienamicengine.killyourneighbor

import android.app.Application
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.json.JSONObject

enum class Screen { LOADING, HOME, CLAIM, LOBBY, GAME }

data class Session(val code: String, val token: String)

/** What a seat is being offered in an invitation link. */
data class Invite(val code: String, val key: String)

data class UiState(
    val screen: Screen = Screen.LOADING,
    val lobby: LobbyState? = null,
    val game: GameState? = null,
    val chat: List<ChatMessage> = emptyList(),
    val log: List<String> = emptyList(),
    val hidden: Set<String> = emptySet(),
    val unread: Int = 0,
    val reconnecting: Boolean = false,
    val notice: Notice? = null,
    val popup: Popup? = null,
    val popupsOn: Boolean = true,
    val savedName: String = "",
    val invite: Invite? = null,
    val prefillCode: String = "",
    val busy: Boolean = false,
)

/** A one-time message for a snackbar; [id] changes so the same text can show twice. */
data class Notice(val id: Long, val text: String, val good: Boolean = false)

class GameViewModel(app: Application) : AndroidViewModel(app) {
    private val prefs = app.getSharedPreferences("kyn", Context.MODE_PRIVATE)
    private val _ui = MutableStateFlow(UiState(popupsOn = prefs.getString("popups", "on") != "off", savedName = prefs.getString("name", "") ?: ""))
    val ui: StateFlow<UiState> = _ui

    private var session: Session? = loadSession()
    private var rejoining = false
    private var quietNext = true
    private var lastTurnMine = false
    private var chatOpen = false
    private var noticeId = 0L
    private val popupQueue = ArrayDeque<Popup>()
    private var popupJob: Job? = null

    private val conn = KynConnection(viewModelScope, reconnectMessage = {
        session?.let { rejoinMessage(it) }
    })

    init {
        viewModelScope.launch { conn.messages.collect { handle(it) } }
        viewModelScope.launch { conn.reconnecting.collect { r -> _ui.update { it.copy(reconnecting = r) } } }
        val s = session
        if (s != null) {
            rejoining = true
            quietNext = true
            conn.connect(rejoinMessage(s))
        } else {
            _ui.update { it.copy(screen = Screen.HOME) }
        }
    }

    // ------------------------------------------------------------------ storage

    private fun loadSession(): Session? {
        val c = prefs.getString("code", null)
        val t = prefs.getString("token", null)
        return if (c != null && t != null) Session(c, t) else null
    }

    private fun saveSession(s: Session?) {
        session = s
        prefs.edit().apply {
            if (s == null) { remove("code"); remove("token") } else { putString("code", s.code); putString("token", s.token) }
        }.apply()
    }

    private fun rejoinMessage(s: Session) = JSONObject().put("t", "rejoin").put("code", s.code).put("token", s.token)

    fun rememberName(name: String) {
        prefs.edit().putString("name", name).apply()
        _ui.update { it.copy(savedName = name) }
    }

    // ------------------------------------------------------------------ entering the app from a link

    /** An https://dienamic-engine.com/kyn/?code=ABCD[&key=...] link. */
    fun openLink(code: String?, key: String?, back: String? = null) {
        val c = (code ?: "").filter { !it.isWhitespace() }.uppercase()
        val k = (key ?: "").trim()
        if (c.isEmpty()) return
        val here = session
        val token = (back ?: "").trim()
        if (token.isNotEmpty() && here == null) {          // a personal link from another device: come back to that seat
            saveSession(Session(c, token))
            rejoining = true
            begin(rejoinMessage(Session(c, token)))
            _ui.update { it.copy(screen = Screen.LOADING) }
            return
        }
        when {
            k.isNotEmpty() && !(here != null && here.code == c) -> {
                if (_ui.value.screen == Screen.HOME || _ui.value.screen == Screen.CLAIM || _ui.value.screen == Screen.LOADING) {
                    _ui.update { it.copy(screen = Screen.CLAIM, invite = Invite(c, k)) }
                }
            }
            else -> _ui.update { if (it.screen == Screen.HOME) it.copy(prefillCode = c) else it }
        }
    }

    // ------------------------------------------------------------------ actions

    private fun begin(first: JSONObject) {
        quietNext = true
        rejoining = first.optString("t") == "rejoin"
        _ui.update { it.copy(busy = true) }
        conn.connect(first)
    }

    fun join(code: String, name: String) {
        rememberName(name)
        begin(JSONObject().put("t", "join").put("code", code.filter { !it.isWhitespace() }.uppercase()).put("name", name))
    }

    fun claim(name: String) {
        val inv = _ui.value.invite ?: return
        rememberName(name)
        begin(JSONObject().put("t", "claim").put("code", inv.code).put("key", inv.key).put("name", name))
    }

    fun cancelClaim() = _ui.update { it.copy(screen = Screen.HOME, invite = null) }

    data class HostOptions(
        val name: String, val cpus: Int, val startEffects: Boolean, val losingScore: Int, val decks: Int,
        val slow: Boolean, val seats: Int, val turnLimit: Int, val customCode: String?,
    )

    fun host(o: HostOptions) {
        rememberName(o.name)
        val m = JSONObject().put("t", "create").put("name", o.name).put("cpus", o.cpus).put("startEffects", o.startEffects)
            .put("losingScore", o.losingScore).put("decks", o.decks)
        if (o.slow) m.put("mode", "slow").put("seats", o.seats).put("turnLimit", o.turnLimit)
        if (!o.customCode.isNullOrBlank()) m.put("code", o.customCode.filter { !it.isWhitespace() }.uppercase())
        begin(m)
    }

    private fun send(vararg p: Pair<String, Any?>) {
        val o = JSONObject()
        p.forEach { o.put(it.first, it.second) }
        conn.send(o)
    }

    private fun act(action: JSONObject) = send("t" to "act", "action" to action)

    fun start() = send("t" to "start")
    fun config(cpus: Int? = null, startEffects: Boolean? = null, losingScore: Int? = null, decks: Int? = null) {
        val o = JSONObject().put("t", "config")
        cpus?.let { o.put("cpus", it) }; startEffects?.let { o.put("startEffects", it) }
        losingScore?.let { o.put("losingScore", it) }; decks?.let { o.put("decks", it) }
        conn.send(o)
    }
    fun play(index: Int) = act(JSONObject().put("type", "play").put("index", index))
    fun draw() = act(JSONObject().put("type", "draw"))
    fun chooseSuit(suit: String) = act(JSONObject().put("type", "suit").put("suit", suit))
    fun knock() = act(JSONObject().put("type", "knock"))
    fun callOut(seat: Int) = act(JSONObject().put("type", "callout").put("target", seat))
    fun nextRound() = send("t" to "next")
    fun rematch() = send("t" to "rematch")
    fun kick(seat: Int) = send("t" to "kick", "seat" to seat)
    fun skipTurn() = send("t" to "skip")
    fun reissue(seat: Any) = send("t" to "reissue", "seat" to seat)
    fun renewTakeover(seat: Int) = send("t" to "renew", "seat" to seat)
    fun say(text: String) { val t = text.trim(); if (t.isNotEmpty()) send("t" to "chat", "text" to t) }
    fun mute(seat: Int, on: Boolean) = send("t" to "mute", "seat" to seat, "on" to on)
    fun chatOff(off: Boolean) = send("t" to "chatoff", "off" to off)

    fun leave() {
        conn.send(JSONObject().put("t", "leave"))
        // the server answers "left"; if the line is already dead, leave anyway
        viewModelScope.launch { delay(1500); if (_ui.value.screen == Screen.LOBBY || _ui.value.screen == Screen.GAME) endSession(null) }
    }

    fun setPopups(on: Boolean) {
        prefs.edit().putString("popups", if (on) "on" else "off").apply()
        if (!on) { popupQueue.clear(); popupJob?.cancel(); popupJob = null }
        _ui.update { it.copy(popupsOn = on, popup = if (on) it.popup else null) }
    }

    fun dismissPopup() { popupJob?.cancel(); popupJob = null; _ui.update { it.copy(popup = null) }; pumpPopups() }

    fun toggleHidden(name: String) = _ui.update { it.copy(hidden = if (name in it.hidden) it.hidden - name else it.hidden + name) }

    fun chatVisible(open: Boolean) {
        chatOpen = open
        if (open) _ui.update { it.copy(unread = 0) }
    }

    fun clearNotice() = _ui.update { it.copy(notice = null) }

    private fun notice(text: String, good: Boolean = false) = _ui.update { it.copy(notice = Notice(++noticeId, text, good)) }

    /** A personal link to get back to this seat from another phone or the website. Keep it private. */
    fun returnLink(): String? = session?.let { "https://dienamic-engine.com/kyn/?code=${it.code}&back=${it.token}" }

    /** For the share sheet: the link a friend opens to take a seat. */
    fun inviteLink(code: String, key: String) = "https://dienamic-engine.com/kyn/?code=$code&key=$key"

    // ------------------------------------------------------------------ messages from the server

    private fun endSession(msg: String?) {
        conn.close()
        saveSession(null)
        rejoining = false
        popupQueue.clear(); popupJob?.cancel(); popupJob = null
        _ui.update {
            it.copy(screen = Screen.HOME, lobby = null, game = null, chat = emptyList(), log = emptyList(), hidden = emptySet(), unread = 0,
                reconnecting = false, popup = null, invite = null, busy = false)
        }
        if (msg != null) notice(msg)
    }

    private fun handle(m: ServerMessage) {
        when (m) {
            is ServerMessage.Hello -> {
                rejoining = false
                saveSession(Session(m.code, m.token))
                _ui.update { it.copy(busy = false, invite = null) }
            }
            is ServerMessage.Lobby -> {
                quietNext = false          // the next state is a round starting, which is news
                _ui.update { it.copy(screen = Screen.LOBBY, lobby = m.lobby, game = null, log = emptyList(), busy = false) }
            }
            is ServerMessage.State -> {
                val s = m.state
                val quiet = quietNext
                quietNext = false
                _ui.update {
                    // a new round (or a replay) starts the log afresh; otherwise new lines are added to it
                    val base = if (s.events.any { e -> e.kind == "start" }) emptyList() else it.log
                    it.copy(screen = Screen.GAME, game = s, busy = false, log = (base + s.lines).takeLast(80))
                }
                if (!quiet && _ui.value.popupsOn) enqueuePopups(Popups.build(s, s.seat))
                turnNudge(s)
            }
            is ServerMessage.Chat -> {
                _ui.update {
                    val mine = m.message.seat != null && m.message.seat == it.game?.seat
                    val bump = !m.message.system && !chatOpen && !mine
                    it.copy(chat = (it.chat + m.message).takeLast(100), unread = if (bump) it.unread + 1 else it.unread)
                }
            }
            is ServerMessage.ChatLog -> _ui.update { it.copy(chat = m.messages) }
            is ServerMessage.Error -> {
                if (rejoining) endSession("That game is no longer available.")
                else { _ui.update { it.copy(busy = false) }; notice(m.msg) }
            }
            is ServerMessage.Replaced -> endSession("This game was opened on another device, so this one was disconnected.")
            is ServerMessage.Kicked -> endSession(m.msg)
            is ServerMessage.Closed -> endSession(m.msg)
            ServerMessage.Left -> endSession(null)
            else -> Unit
        }
    }

    // ------------------------------------------------------------------ pop-ups and nudges

    private fun enqueuePopups(list: List<Popup>) {
        list.forEach { popupQueue.addLast(it) }
        while (popupQueue.size > 4) popupQueue.removeFirst()
        pumpPopups()
    }

    private fun pumpPopups() {
        if (popupJob != null || popupQueue.isEmpty()) return
        popupJob = viewModelScope.launch {
            while (popupQueue.isNotEmpty()) {
                _ui.update { it.copy(popup = popupQueue.removeFirst()) }
                delay(if (popupQueue.isEmpty()) 3000 else 1900)
                _ui.update { it.copy(popup = null) }
                delay(250)
            }
            popupJob = null
        }
    }

    private fun turnNudge(s: GameState) {
        val mine = s.myTurn
        if (mine && !lastTurnMine) buzz()
        lastTurnMine = mine
    }

    @Suppress("DEPRECATION")
    private fun buzz() {
        val v = getApplication<Application>().getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator ?: return
        if (Build.VERSION.SDK_INT >= 26) v.vibrate(VibrationEffect.createOneShot(120, VibrationEffect.DEFAULT_AMPLITUDE)) else v.vibrate(120)
    }

    override fun onCleared() { conn.close() }
}
