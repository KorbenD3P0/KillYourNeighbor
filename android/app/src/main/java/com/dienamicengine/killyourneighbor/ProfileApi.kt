package com.dienamicengine.killyourneighbor

import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import kotlin.coroutines.resume

/** What came back from a profile request: the profile, the profile being gone, a refusal with the server's words, or no answer. */
sealed interface ProfileResult {
    data class Ok(val profile: ServerMessage.Profile) : ProfileResult
    data object Deleted : ProfileResult
    data class Refused(val message: String) : ProfileResult
    data object Offline : ProfileResult
}

/** Profile requests, each over its own short-lived socket (like [GamesLookup]), so they work whatever else the app is doing. */
class ProfileApi(
    private val url: String = KynConnection.DEFAULT_URL,
    private val origin: String = KynConnection.DEFAULT_ORIGIN,
    private val client: OkHttpClient = OkHttpClient(),
) {
    suspend fun create(name: String) = ask(JSONObject().put("t", "profile_new").put("name", name))
    suspend fun open(p: SavedProfile, limit: Int = 20, before: Int? = null) =
        ask(withLogin(JSONObject().put("t", "profile_get").put("limit", limit).also { o -> before?.let { o.put("before", it) } }, p.id, p.secret))
    suspend fun openWith(id: String, secret: String) = ask(withLogin(JSONObject().put("t", "profile_get"), id, secret))
    suspend fun rename(p: SavedProfile, name: String) = ask(withLogin(JSONObject().put("t", "profile_rename").put("name", name), p.id, p.secret))
    suspend fun delete(p: SavedProfile) = ask(withLogin(JSONObject().put("t", "profile_delete"), p.id, p.secret))

    private fun withLogin(o: JSONObject, id: String, secret: String) = o.put("id", id).put("secret", secret)

    // ---- circles: the same person proves who they are with every request

    suspend fun circles(p: SavedProfile) = circleAsk(login(JSONObject().put("t", "circle_list"), p))
    suspend fun circleNew(p: SavedProfile, name: String) = circleAsk(login(JSONObject().put("t", "circle_new").put("name", name), p))
    suspend fun circleJoin(p: SavedProfile, code: String) = circleAsk(login(JSONObject().put("t", "circle_join").put("code", code), p))
    suspend fun circleOpen(p: SavedProfile, circle: Int) = circleAsk(login(JSONObject().put("t", "circle_get").put("circle", circle), p))
    suspend fun circleLeave(p: SavedProfile, circle: Int) = circleAsk(login(JSONObject().put("t", "circle_leave").put("circle", circle), p))
    suspend fun circleRemove(p: SavedProfile, circle: Int, member: String) =
        circleAsk(login(JSONObject().put("t", "circle_remove").put("circle", circle).put("member", member), p))
    suspend fun circleRename(p: SavedProfile, circle: Int, name: String) =
        circleAsk(login(JSONObject().put("t", "circle_rename").put("circle", circle).put("name", name), p))

    // ---- phone notifications

    suspend fun pushStatus(): PushResult = pushAsk(JSONObject().put("t", "push_status"))
    suspend fun pushRegister(code: String, token: String, device: String): PushResult =
        pushAsk(JSONObject().put("t", "push_register").put("code", code).put("token", token).put("device", device))
    suspend fun pushUnregister(code: String, token: String, device: String): PushResult =
        pushAsk(JSONObject().put("t", "push_unregister").put("code", code).put("token", token).put("device", device))

    private suspend fun pushAsk(msg: JSONObject): PushResult =
        when (val m = raw(msg)) {
            is ServerMessage.PushStatus -> if (m.enabled) PushResult.Done else PushResult.Unavailable
            is ServerMessage.PushRegistered, is ServerMessage.PushUnregistered -> PushResult.Done
            is ServerMessage.Error -> if (m.msg.contains("aren't available")) PushResult.Unavailable else PushResult.Refused(m.msg)
            else -> PushResult.Offline
        }

    // ---- moving to another device

    /** A transfer code carrying [profile] (if signed in) and these [games] as (code, token) pairs. */
    suspend fun handoffNew(profile: SavedProfile?, games: List<Pair<String, String>>): HandoffResult {
        val o = JSONObject().put("t", "handoff_new").put("games", org.json.JSONArray(games.map { JSONObject().put("code", it.first).put("token", it.second) }))
        if (profile != null) login(o, profile)
        return handoffAsk(o)
    }
    suspend fun handoffClaim(code: String) = handoffAsk(JSONObject().put("t", "handoff_claim").put("code", code))

    private suspend fun handoffAsk(msg: JSONObject): HandoffResult =
        when (val m = raw(msg)) {
            is ServerMessage.Handoff -> HandoffResult.Made(m)
            is ServerMessage.HandoffData -> HandoffResult.Got(m)
            is ServerMessage.Error -> HandoffResult.Refused(m.msg)
            else -> HandoffResult.Offline
        }

    private fun login(o: JSONObject, p: SavedProfile) = withLogin(o, p.id, p.secret)

    private suspend fun circleAsk(msg: JSONObject): CircleResult =
        when (val m = raw(msg)) {
            is ServerMessage.Circle -> CircleResult.One(m)
            is ServerMessage.Circles -> CircleResult.Many(m.circles)
            is ServerMessage.Error -> CircleResult.Refused(m.msg)
            else -> CircleResult.Offline
        }

    private suspend fun ask(msg: JSONObject): ProfileResult =
        when (val m = raw(msg)) {
            is ServerMessage.Profile -> ProfileResult.Ok(m)
            ServerMessage.ProfileDeleted -> ProfileResult.Deleted
            is ServerMessage.Error -> ProfileResult.Refused(m.msg)
            else -> ProfileResult.Offline
        }

    /** Send one request and return the server's first reply of a kind that answers it, or null if there was none in time. */
    private suspend fun raw(msg: JSONObject, timeoutMs: Long = 8000): ServerMessage? =
        withTimeoutOrNull(timeoutMs) {
            suspendCancellableCoroutine<ServerMessage?> { cont ->
                val request = Request.Builder().url(url).header("Origin", origin).build()
                val socket = client.newWebSocket(request, object : WebSocketListener() {
                    override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send(msg.toString()) }

                    override fun onMessage(webSocket: WebSocket, text: String) {
                        val m = try { ServerMessage.parse(text) } catch (e: Exception) { return }
                        when (m) {
                            is ServerMessage.Profile, ServerMessage.ProfileDeleted, is ServerMessage.Circle,
                            is ServerMessage.Circles, is ServerMessage.Handoff, is ServerMessage.HandoffData, is ServerMessage.Error,
                            is ServerMessage.PushStatus, is ServerMessage.PushRegistered, is ServerMessage.PushUnregistered -> {}
                            else -> return
                        }
                        if (cont.isActive) cont.resume(m)
                        webSocket.close(1000, null)
                    }

                    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { if (cont.isActive) cont.resume(null) }
                })
                cont.invokeOnCancellation { socket.cancel() }
            }
        }
}

/** What came back from a circle request. */
sealed interface CircleResult {
    data class One(val circle: ServerMessage.Circle) : CircleResult
    data class Many(val circles: List<CircleSummary>) : CircleResult
    data class Refused(val message: String) : CircleResult
    data object Offline : CircleResult
}

/** What came back from a transfer request. */
sealed interface HandoffResult {
    data class Made(val code: ServerMessage.Handoff) : HandoffResult
    data class Got(val data: ServerMessage.HandoffData) : HandoffResult
    data class Refused(val message: String) : HandoffResult
    data object Offline : HandoffResult
}

/** What came back from a notification request. [Unavailable] means the server cannot send notifications (no key configured). */
sealed interface PushResult {
    data object Done : PushResult
    data object Unavailable : PushResult
    data class Refused(val message: String) : PushResult
    data object Offline : PushResult
}
