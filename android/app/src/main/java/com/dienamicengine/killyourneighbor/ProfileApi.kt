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

    private suspend fun ask(msg: JSONObject, timeoutMs: Long = 8000): ProfileResult =
        withTimeoutOrNull(timeoutMs) {
            suspendCancellableCoroutine<ProfileResult> { cont ->
                val request = Request.Builder().url(url).header("Origin", origin).build()
                val socket = client.newWebSocket(request, object : WebSocketListener() {
                    override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send(msg.toString()) }

                    override fun onMessage(webSocket: WebSocket, text: String) {
                        val result = when (val m = try { ServerMessage.parse(text) } catch (e: Exception) { return }) {
                            is ServerMessage.Profile -> ProfileResult.Ok(m)
                            ServerMessage.ProfileDeleted -> ProfileResult.Deleted
                            is ServerMessage.Error -> ProfileResult.Refused(m.msg)
                            else -> return
                        }
                        if (cont.isActive) cont.resume(result)
                        webSocket.close(1000, null)
                    }

                    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { if (cont.isActive) cont.resume(ProfileResult.Offline) }
                })
                cont.invokeOnCancellation { socket.cancel() }
            }
        } ?: ProfileResult.Offline
}
