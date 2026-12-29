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

/** TITLE: start here, with the list of games in progress. HOME: the join/host forms. */
enum class Screen { LOADING, TITLE, HOME, CLAIM, LOBBY, GAME, PROFILE, CIRCLES, CIRCLE, TRANSFER }

data class Session(val code: String, val token: String)

/** The profile page's content. [loading] is true while a request is out; [offline] means the last one got no answer. */
data class ProfileView(
    val stats: ProfileStats? = null, val history: List<HistoryGame> = emptyList(), val achievements: List<Achievement> = emptyList(),
    val loading: Boolean = false, val offline: Boolean = false, val showRecovery: Boolean = false,
)

/** The circles screens' content. [open] is the circle whose leaderboard is showing. */
data class CircleView(
    val list: List<CircleSummary> = emptyList(), val open: ServerMessage.Circle? = null,
    val loading: Boolean = false, val offline: Boolean = false,
)

/** Phone notifications for "it's your turn". [available] is false when this build has no Firebase config or the server has no key. */
data class PushState(val available: Boolean = false, val on: Boolean = false, val needsPermission: Boolean = false)

/** The transfer screen: [code] is the code to type on the other device once one has been made. */
data class TransferView(val code: String? = null, val minutes: Int = 10, val loading: Boolean = false, val incoming: String? = null)

/** One row of "My games": what we saved, plus what the server last said about it (null until it answers). */
data class GameRow(val saved: SavedGame, val summary: GameSummary?)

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
    val games: List<GameRow> = emptyList(),
    val gamesLoading: Boolean = false,
    val gamesOffline: Boolean = false,
    val profile: SavedProfile? = null,
    val profileView: ProfileView = ProfileView(),
    val circleView: CircleView = CircleView(),
    val transfer: TransferView = TransferView(),
    val push: PushState = PushState(),
    /** True while this screen is only watching a table (no seat, no hand): the big-screen view. */
    val watching: Boolean = false,
    /** Reactions on show right now, oldest first. */
    val reactions: List<Reaction> = emptyList(),
)

/** A one-time message for a snackbar; [id] changes so the same text can show twice. */
data class Notice(val id: Long, val text: String, val good: Boolean = false)

class GameViewModel(app: Application) : AndroidViewModel(app) {
    private val prefs = app.getSharedPreferences("kyn", Context.MODE_PRIVATE)
    private val _ui = MutableStateFlow(UiState(popupsOn = prefs.getString("popups", "on") != "off", savedName = prefs.getString("name", "") ?: ""))
    val ui: StateFlow<UiState> = _ui

    private val saved = SavedGames(object : KeyValue {
        override fun get(key: String) = prefs.getString(key, null)
        override fun put(key: String, value: String?) { prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
    })
    private val profiles = ProfileStore(object : KeyValue {
        override fun get(key: String) = prefs.getString(key, null)
        override fun put(key: String, value: String?) { prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
    })
    private val profileApi = ProfileApi()
    private val pushBook = PushBook(object : KeyValue {
        override fun get(key: String) = prefs.getString(key, null)
        override fun put(key: String, value: String?) { prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
    })
    private val lookup = GamesLookup()
    private var lookupJob: Job? = null

    /** The game this screen is in right now, if any. */
    private var session: Session? = null
    private var watchCode: String? = null      // set while this screen is watching a table rather than sitting at it
    private var watchPending = false           // asked to watch, no answer yet
    private var rejoining = false
    private var quietNext = true
    private var lastTurnMine = false
    private var chatOpen = false
    private var noticeId = 0L
    private var reactionId = 0L
    private val popupQueue = ArrayDeque<Popup>()
    private var popupJob: Job? = null

    private val conn = KynConnection(viewModelScope, reconnectMessage = {
        session?.let { rejoinMessage(it) } ?: watchCode?.let { watchMessage(it) }
    })

    init {
        viewModelScope.launch { conn.messages.collect { handle(it) } }
        viewModelScope.launch { conn.reconnecting.collect { r -> _ui.update { it.copy(reconnecting = r) } } }
        _ui.update { it.copy(profile = profiles.get()) }
        refreshPush()
        showTitle()
    }

    // ------------------------------------------------------------------ profile

    fun showProfile() {
        _ui.update { it.copy(screen = Screen.PROFILE, profileView = it.profileView.copy(showRecovery = false)) }
        refreshProfile()
    }

    /** Fetch stats and history for the signed-in profile. If the server no longer knows it, this phone signs out. */
    fun refreshProfile() {
        val p = _ui.value.profile ?: return
        _ui.update { it.copy(profileView = it.profileView.copy(loading = true)) }
        viewModelScope.launch {
            when (val r = profileApi.open(p)) {
                is ProfileResult.Ok -> {
                    if (r.profile.name != p.name) { profiles.rename(r.profile.name); rememberName(r.profile.name) }
                    _ui.update { it.copy(profile = profiles.get(), profileView = it.profileView.copy(stats = r.profile.stats, history = r.profile.history, achievements = r.profile.achievements, loading = false, offline = false)) }
                }
                is ProfileResult.Refused -> { signedOut(); notice("That profile no longer exists, so this phone signed out of it.") }
                else -> _ui.update { it.copy(profileView = it.profileView.copy(loading = false, offline = true)) }
            }
        }
    }

    private fun signedIn(p: SavedProfile, say: String) {
        profiles.save(p)
        rememberName(p.name)
        _ui.update { it.copy(profile = p, profileView = ProfileView(showRecovery = true)) }
        notice(say, good = true)
        refreshProfile()
    }

    private fun signedOut() {
        profiles.clear()
        _ui.update { it.copy(profile = null, profileView = ProfileView(), circleView = CircleView()) }
    }

    private fun profileFailed(r: ProfileResult) {
        _ui.update { it.copy(profileView = it.profileView.copy(loading = false)) }
        notice(if (r is ProfileResult.Refused) r.message else "Can\u2019t reach the server. Try again in a moment.")
    }

    fun createProfile(name: String) {
        _ui.update { it.copy(profileView = it.profileView.copy(loading = true)) }
        viewModelScope.launch {
            when (val r = profileApi.create(name)) {
                is ProfileResult.Ok -> signedIn(SavedProfile(r.profile.id, r.profile.secret!!, r.profile.name), "Profile created. Save your recovery code.")
                else -> profileFailed(r)
            }
        }
    }

    /** Sign in on this phone with a recovery code from another device. */
    fun signIn(code: String) {
        val parsed = parseRecoveryCode(code)
        if (parsed == null) { notice("That doesn\u2019t look like a recovery code. It is 8 letters or numbers, a dash, then a longer code."); return }
        _ui.update { it.copy(profileView = it.profileView.copy(loading = true)) }
        viewModelScope.launch {
            when (val r = profileApi.openWith(parsed.first, parsed.second)) {
                is ProfileResult.Ok -> signedIn(SavedProfile(parsed.first, parsed.second, r.profile.name), "Signed in as ${r.profile.name}.")
                else -> profileFailed(r)
            }
        }
    }

    fun renameProfile(name: String) {
        val p = _ui.value.profile ?: return
        viewModelScope.launch {
            when (val r = profileApi.rename(p, name)) {
                is ProfileResult.Ok -> { profiles.rename(r.profile.name); rememberName(r.profile.name); _ui.update { it.copy(profile = profiles.get()) } }
                else -> profileFailed(r)
            }
        }
    }

    /** Forget the profile on this phone only. It still exists, and the recovery code still opens it. */
    fun signOut() { signedOut(); notice("Signed out on this phone.") }

    /** Permanently remove the profile and its history from the server, then sign out. */
    fun deleteProfile() {
        val p = _ui.value.profile ?: return
        viewModelScope.launch {
            when (val r = profileApi.delete(p)) {
                ProfileResult.Deleted -> { signedOut(); notice("Your profile and history were deleted.") }
                is ProfileResult.Refused -> { signedOut(); notice("That profile no longer exists.") }
                else -> notice("Can\u2019t reach the server, so nothing was deleted. Try again in a moment.")
            }
        }
    }

    fun toggleRecovery() = _ui.update { it.copy(profileView = it.profileView.copy(showRecovery = !it.profileView.showRecovery)) }

    // ------------------------------------------------------------------ phone notifications

    /** Work out what the title screen should offer: only when Firebase is set up here, and the person has not already said yes. */
    fun refreshPush() {
        val ctx = getApplication<Application>()
        val available = Push.available(ctx)
        val on = available && pushBook.enabled() && Push.allowed(ctx)
        _ui.update { it.copy(push = PushState(available, on, available && Push.needsPermissionRequest(ctx))) }
    }

    /** The person asked for notifications (and, on Android 13+, granted the permission). */
    fun enablePush() {
        viewModelScope.launch {
            val ctx = getApplication<Application>()
            when (profileApi.pushStatus()) {
                PushResult.Unavailable -> { notice("Notifications aren\u2019t switched on at the game server yet. Try again later."); return@launch }
                PushResult.Done -> {}
                else -> { notice("Can\u2019t reach the server. Try again in a moment."); return@launch }
            }
            if (!Push.allowed(ctx)) { notice("Notifications are turned off for this app in Android settings."); return@launch }
            pushBook.setEnabled(true)
            refreshPush()
            notice("You\u2019ll get a nudge when it\u2019s your turn in a take-your-time game.", good = true)
            val current = _ui.value.game?.takeIf { it.slow && it.seat != null }?.let { g -> saved.find(g.code) }
            registerForPush((_ui.value.games.mapNotNull { r -> r.summary?.takeIf { it.slow }?.let { r.saved } } + listOfNotNull(current)).distinctBy { it.code })
        }
    }

    fun disablePush() {
        viewModelScope.launch {
            val (token, codes) = pushBook.registered()
            pushBook.setEnabled(false)
            pushBook.clearRegistered()
            refreshPush()
            notice("Notifications are off.", good = true)
            if (token != null) codes.forEach { c -> saved.find(c)?.let { g -> profileApi.pushUnregister(g.code, g.token, token) } }
        }
    }

    private val pushTried = mutableSetOf<String>()

    /** Playing a take-your-time game right now: make sure this phone is registered for it, without waiting for the title screen's list to refresh. */
    private fun registerCurrentGameForPush(code: String) {
        if (!pushTried.add(code)) return
        viewModelScope.launch {
            val game = saved.find(code)
            if (game == null) { pushTried.remove(code); return@launch }
            registerForPush(listOf(game))
            val token = Push.token(getApplication<Application>())
            if (token != null && pushBook.enabled() && pushBook.pending(token, listOf(code)).isNotEmpty()) pushTried.remove(code)     // did not go through: try again next time
        }
    }

    /** Register this phone for each of these take-your-time games it has not been registered for yet. Failures are retried next time. */
    private suspend fun registerForPush(slow: List<SavedGame>) {
        val ctx = getApplication<Application>()
        if (slow.isEmpty() || !pushBook.enabled() || !Push.allowed(ctx)) return
        val token = Push.token(ctx) ?: return
        val todo = pushBook.pending(token, slow.map { it.code })
        slow.filter { it.code in todo }.forEach { g ->
            if (profileApi.pushRegister(g.code, g.token, token) == PushResult.Done) pushBook.markRegistered(token, g.code)
        }
    }

    // ------------------------------------------------------------------ moving to another device

    fun showTransfer() = _ui.update { it.copy(screen = Screen.TRANSFER, transfer = TransferView()) }

    /**
     * A scanned "Send to my phone" link: show the transfer screen with the code ready, and wait for the person to press Move here.
     * It never claims by itself (a link from someone else could swap the profile on this phone), and never pulls anyone out of a game.
     */
    fun openTransferLink(code: String) {
        val inGame = _ui.value.screen == Screen.LOBBY || _ui.value.screen == Screen.GAME
        if (inGame) { notice("A transfer link was opened. Go back to the title screen, then open it again."); return }
        _ui.update { it.copy(screen = Screen.TRANSFER, transfer = TransferView(incoming = code)) }
    }

    /** How many things a transfer code from this phone would carry: whether signed in, and how many saved games. */
    fun transferContents(): Pair<Boolean, Int> = (_ui.value.profile != null) to saved.all().size

    fun makeTransferCode() {
        val (hasProfile, n) = transferContents()
        if (!hasProfile && n == 0) { notice("There is nothing here to carry yet. Create a profile or join a game first."); return }
        _ui.update { it.copy(transfer = it.transfer.copy(loading = true)) }
        viewModelScope.launch {
            when (val r = profileApi.handoffNew(_ui.value.profile, saved.all().map { it.code to it.token })) {
                is HandoffResult.Made -> _ui.update { it.copy(transfer = TransferView(r.code.code, maxOf(1, r.code.expiresSeconds / 60))) }
                is HandoffResult.Refused -> {
                    _ui.update { it.copy(transfer = it.transfer.copy(loading = false)) }
                    notice(r.message)
                    if (r.message.contains("profile could not be opened")) signedOut()        // the server forgot it
                }
                else -> { _ui.update { it.copy(transfer = it.transfer.copy(loading = false)) }; notice("Can\u2019t reach the server. Try again in a moment.") }
            }
        }
    }

    /** Redeem a transfer code from the website or another phone: take over its profile and games on this phone. */
    /** What was typed or pasted in "Receive here": a personal link or invitation copied from a game, or a transfer code. */
    fun receive(text: String) {
        if (parseGameLink(text) != null) { openPastedLink(text); return }
        claimTransfer(text.filter { it.isLetterOrDigit() }.take(12))
    }

    fun claimTransfer(code: String) {
        _ui.update { it.copy(transfer = it.transfer.copy(loading = true)) }
        viewModelScope.launch {
            when (val r = profileApi.handoffClaim(code)) {
                is HandoffResult.Got -> {
                    val got = mutableListOf<String>()
                    r.data.profile?.let { p ->
                        profiles.save(p); rememberName(p.name)
                        _ui.update { it.copy(profile = p, profileView = ProfileView()) }
                        got += "your profile"
                    }
                    r.data.games.forEach { g -> saved.save(g.code, g.token, g.name) }
                    if (r.data.games.isNotEmpty()) got += if (r.data.games.size == 1) "1 game" else "${r.data.games.size} games"
                    _ui.update { it.copy(transfer = TransferView()) }
                    showTitle()
                    notice("Moved ${got.joinToString(" and ")} to this phone.", good = true)
                }
                is HandoffResult.Refused -> { _ui.update { it.copy(transfer = it.transfer.copy(loading = false)) }; notice(r.message) }
                else -> { _ui.update { it.copy(transfer = it.transfer.copy(loading = false)) }; notice("Can\u2019t reach the server. Try again in a moment.") }
            }
        }
    }

    // ------------------------------------------------------------------ circles

    fun showCircles() {
        if (_ui.value.profile == null) return
        _ui.update { it.copy(screen = Screen.CIRCLES) }
        refreshCircles()
    }

    fun backToProfile() = _ui.update { it.copy(screen = Screen.PROFILE) }

    fun backToCircles() { _ui.update { it.copy(screen = Screen.CIRCLES, circleView = it.circleView.copy(open = null)) }; refreshCircles() }

    fun refreshCircles() {
        val p = _ui.value.profile ?: return
        _ui.update { it.copy(circleView = it.circleView.copy(loading = true)) }
        viewModelScope.launch { circleResult(profileApi.circles(p)) }
    }

    fun openCircle(id: Int) {
        val p = _ui.value.profile ?: return
        _ui.update { it.copy(screen = Screen.CIRCLE, circleView = it.circleView.copy(loading = true)) }
        viewModelScope.launch { circleResult(profileApi.circleOpen(p, id)) }
    }

    fun refreshOpenCircle() = _ui.value.circleView.open?.let { openCircle(it.id) }

    fun createCircle(name: String) = circleAction({ p -> profileApi.circleNew(p, name) }, "Circle made. Share its code so friends can join.")
    fun joinCircle(code: String) = circleAction({ p -> profileApi.circleJoin(p, code) }, "You joined the circle.")
    fun renameCircle(name: String) = _ui.value.circleView.open?.let { c -> circleAction({ p -> profileApi.circleRename(p, c.id, name) }, "Circle renamed.") }
    fun removeFromCircle(member: String) = _ui.value.circleView.open?.let { c -> circleAction({ p -> profileApi.circleRemove(p, c.id, member) }, "Removed.") }

    fun leaveCircle() {
        val c = _ui.value.circleView.open ?: return
        circleAction({ p -> profileApi.circleLeave(p, c.id) }, "You left ${c.name}.")
    }

    private fun circleAction(call: suspend (SavedProfile) -> CircleResult, done: String) {
        val p = _ui.value.profile ?: return
        _ui.update { it.copy(circleView = it.circleView.copy(loading = true)) }
        viewModelScope.launch { circleResult(call(p), done) }
    }

    private fun circleResult(r: CircleResult, say: String? = null) {
        when (r) {
            is CircleResult.One -> {
                _ui.update { it.copy(screen = Screen.CIRCLE, circleView = it.circleView.copy(open = r.circle, loading = false, offline = false)) }
                say?.let { notice(it, good = true) }
            }
            is CircleResult.Many -> {
                _ui.update { it.copy(screen = Screen.CIRCLES, circleView = CircleView(list = r.circles)) }
                say?.let { notice(it, good = true) }
            }
            is CircleResult.Refused -> {
                _ui.update { it.copy(circleView = it.circleView.copy(loading = false)) }
                notice(r.message)
                // a circle that is gone, or that we were removed from, belongs back on the list
                if (_ui.value.screen == Screen.CIRCLE && (r.message.contains("no longer exists") || r.message.contains("not in that circle"))) backToCircles()
            }
            CircleResult.Offline -> {
                _ui.update { it.copy(circleView = it.circleView.copy(loading = false, offline = true)) }
                notice("Can\u2019t reach the server. Try again in a moment.")
            }
        }
    }

    // ------------------------------------------------------------------ storage

    // ------------------------------------------------------------------ the title screen and My games

    private fun rows(summaries: Map<String, GameSummary> = emptyMap()) =
        saved.all().map { GameRow(it, summaries[it.code]) }

    fun showTitle() {
        _ui.update { it.copy(screen = Screen.TITLE, games = rows(it.games.mapNotNull { r -> r.summary?.let { s -> r.saved.code to s } }.toMap()), invite = null) }
        refreshGames()
    }

    /** Ask the server how every saved game is going. Games the server says are over are dropped from the list. */
    fun refreshGames() {
        if (lookupJob?.isActive == true) return
        val list = saved.all()
        if (list.isEmpty()) { _ui.update { it.copy(games = emptyList(), gamesLoading = false, gamesOffline = false) }; return }
        _ui.update { it.copy(gamesLoading = true) }
        lookupJob = viewModelScope.launch {
            val out = lookup.summaries(list)
            if (out == null) {
                _ui.update { it.copy(gamesLoading = false, gamesOffline = true) }
                return@launch
            }
            val gone = out.filter { it.gone }.map { it.code }
            gone.forEach { saved.remove(it); pushBook.markGone(it) }
            val live = out.filter { !it.gone }.associateBy { it.code }
            _ui.update { it.copy(games = rows(live), gamesLoading = false, gamesOffline = false) }
            registerForPush(list.filter { live[it.code]?.slow == true })
            if (gone.isNotEmpty()) notice(if (gone.size == 1) "A finished game was removed from your list." else "${gone.size} finished games were removed from your list.")
        }
    }

    /** Open a game from the list: rejoin the seat we hold in it. */
    fun resume(code: String) {
        val g = saved.find(code) ?: return
        saved.touch(code)
        session = Session(g.code, g.token)
        _ui.update { it.copy(screen = Screen.LOADING) }
        begin(rejoinMessage(Session(g.code, g.token)))
    }

    /** Leave the table but keep the seat: back to the list while the game carries on without us. */
    fun toTitle() {
        conn.close()
        session = null
        watchCode = null; watchPending = false
        rejoining = false
        popupQueue.clear(); popupJob?.cancel(); popupJob = null
        _ui.update { it.copy(lobby = null, game = null, chat = emptyList(), log = emptyList(), hidden = emptySet(), unread = 0, reconnecting = false, popup = null, busy = false, watching = false, reactions = emptyList()) }
        showTitle()
    }

    fun showHome() = _ui.update { it.copy(screen = Screen.HOME) }

    /** Forget a game in the list for good (the seat stays taken until the host removes it). */
    fun forget(code: String) {
        saved.find(code)?.let { g -> pushBook.registered().first?.let { t -> viewModelScope.launch { profileApi.pushUnregister(g.code, g.token, t) } } }
        pushBook.markGone(code)
        saved.remove(code)
        _ui.update { it.copy(games = it.games.filter { r -> r.saved.code != code }) }
    }

    private fun watchMessage(code: String) = JSONObject().put("t", "watch").put("code", code)

    /** Show a game on this screen as a table screen: everyone's scores and the top card, never any hand. Nothing is saved. */
    fun watch(code: String) {
        val c = code.filter { !it.isWhitespace() }.uppercase()
        if (c.isEmpty()) return
        session = null
        watchCode = c
        watchPending = true
        popupQueue.clear(); popupJob?.cancel(); popupJob = null
        _ui.update { it.copy(screen = Screen.LOADING, lobby = null, game = null, chat = emptyList(), log = emptyList(), hidden = emptySet(), unread = 0, popup = null) }
        quietNext = true
        rejoining = false
        _ui.update { it.copy(busy = true) }
        conn.connect(watchMessage(c))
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
        val token = (back ?: "").trim()
        val inGame = _ui.value.screen == Screen.LOBBY || _ui.value.screen == Screen.GAME
        if (token.isNotEmpty()) {      // a personal link from another device: come back to that seat (its token wins over an older one)
            saved.save(c, token, saved.find(c)?.name ?: _ui.value.savedName)
            if (!inGame) resume(c) else notice("Added that game to your list.", good = true)
            return
        }
        when {
            inGame -> Unit                                      // never pull someone out of the game they are playing
            saved.find(c) != null -> resume(c)                  // a link to a game we already sit in: just go back to it
            k.isNotEmpty() -> _ui.update { it.copy(screen = Screen.CLAIM, invite = Invite(c, k)) }
            else -> _ui.update { it.copy(screen = Screen.HOME, prefillCode = c) }
        }
    }

    /** A link pasted into the app, e.g. "my personal link" copied from the website to carry a game over. */
    fun openPastedLink(text: String) {
        val link = parseGameLink(text)
        if (link == null) { notice("That doesn’t look like a game link. Copy the whole link from the game page."); return }
        openLink(link.code, link.key, link.back)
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

    fun cancelClaim() = showTitle()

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
        val code = session?.code
        viewModelScope.launch { delay(1500); if (_ui.value.screen == Screen.LOBBY || _ui.value.screen == Screen.GAME) endSession(null, code) }
    }

    fun setPopups(on: Boolean) {
        prefs.edit().putString("popups", if (on) "on" else "off").apply()
        if (!on) { popupQueue.clear(); popupJob?.cancel(); popupJob = null }
        _ui.update { it.copy(popupsOn = on, popup = if (on) it.popup else null) }
    }

    fun dismissPopup() { popupJob?.cancel(); popupJob = null; _ui.update { it.copy(popup = null) }; pumpPopups() }

    /** Send a one-tap reaction. The server rate-limits it and answers an error if chat is off or we are muted. */
    fun react(emote: String) = send("t" to "emote", "emote" to emote)

    private fun showReaction(m: ServerMessage.EmoteSeen) {
        val e = Emotes.find(m.emote) ?: return
        if (m.name in _ui.value.hidden) return                  // someone hidden in table talk stays hidden here too
        val r = Reaction(++reactionId, m.seat, m.name, e)
        _ui.update { it.copy(reactions = (it.reactions.filter { x -> !(x.name == r.name) } + r).takeLast(8)) }   // a new one replaces that player's last
        viewModelScope.launch {
            delay(if (_ui.value.watching) 5000 else 3500)
            _ui.update { it.copy(reactions = it.reactions.filter { x -> x.id != r.id }) }
        }
    }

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

    /** The game is over for us (left, removed, closed, no longer there): forget it and go back to the list. */
    private fun endSession(msg: String?, code: String? = session?.code, keepSeat: Boolean = false) {
        conn.close()
        if (code != null && !keepSeat) saved.remove(code)
        session = null
        watchCode = null; watchPending = false
        rejoining = false
        popupQueue.clear(); popupJob?.cancel(); popupJob = null
        _ui.update {
            it.copy(lobby = null, game = null, chat = emptyList(), log = emptyList(), hidden = emptySet(), unread = 0,
                reconnecting = false, popup = null, invite = null, busy = false, watching = false, reactions = emptyList())
        }
        showTitle()
        if (msg != null) notice(msg)
    }

    private fun handle(m: ServerMessage) {
        when (m) {
            is ServerMessage.Hello -> {
                rejoining = false
                session = Session(m.code, m.token)
                saved.save(m.code, m.token, m.name)
                // count this game for the signed-in profile (a failure just means it is not counted)
                _ui.value.profile?.let { p -> send("t" to "bind", "id" to p.id, "secret" to p.secret) }
                _ui.update { it.copy(busy = false, invite = null) }
            }
            is ServerMessage.EmoteSeen -> showReaction(m)
            ServerMessage.Watching -> { watchPending = false; _ui.update { it.copy(watching = true, busy = false) } }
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
                if (s.slow && s.seat != null) registerCurrentGameForPush(s.code)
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
                if (rejoining) {
                    // a rate-limit answer says nothing about the game, so keep the seat; anything else means it is gone
                    val limited = m.msg.startsWith("Too many")
                    endSession(if (limited) m.msg else "That game is no longer available.", keepSeat = limited)
                }
                else if (_ui.value.watching) endSession(m.msg)          // the table we were watching is gone
                else if (watchPending) {        // no such game, or the table has all the screens it allows: say so and stay out
                    conn.close(); watchCode = null; watchPending = false
                    _ui.update { it.copy(busy = false) }
                    showHome(); notice(m.msg)
                }
                else { _ui.update { it.copy(busy = false) }; notice(m.msg) }
            }
            is ServerMessage.Replaced -> endSession("This game was opened on another device, so this one was disconnected.", keepSeat = true)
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
                // long enough to read, even with more waiting; a tap moves on sooner (nobody taps a table screen)
                delay(if (_ui.value.watching) 6000L else 8000L)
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
