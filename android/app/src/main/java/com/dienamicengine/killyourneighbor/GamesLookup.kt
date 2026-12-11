package com.dienamicengine.killyourneighbor

import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import kotlin.coroutines.resume

/**
 * Asks the server how each saved game is going, over a short-lived socket that is closed straight after
 * the answer. The game screen keeps its own connection; this is only for the "My games" list.
 */
class GamesLookup(
    private val url: String = KynConnection.DEFAULT_URL,
    private val origin: String = KynConnection.DEFAULT_ORIGIN,
    private val client: OkHttpClient = OkHttpClient(),
) {
    /** One summary per saved game, in the same order, or null if the server could not be reached in time. */
    suspend fun summaries(saved: List<SavedGame>, timeoutMs: Long = 8000): List<GameSummary>? {
        if (saved.isEmpty()) return emptyList()
        return withTimeoutOrNull(timeoutMs) {
            suspendCancellableCoroutine { cont ->
                val list = JSONArray()
                saved.forEach { list.put(JSONObject().put("code", it.code).put("token", it.token)) }
                val request = Request.Builder().url(url).header("Origin", origin).build()
                val socket = client.newWebSocket(request, object : WebSocketListener() {
                    override fun onOpen(webSocket: WebSocket, response: Response) {
                        webSocket.send(JSONObject().put("t", "games").put("games", list).toString())
                    }

                    override fun onMessage(webSocket: WebSocket, text: String) {
                        val msg = try { ServerMessage.parse(text) } catch (e: Exception) { return }
                        when (msg) {
                            is ServerMessage.Games -> { if (cont.isActive) cont.resume(msg.games); webSocket.close(1000, null) }
                            is ServerMessage.Error -> { if (cont.isActive) cont.resume(null); webSocket.close(1000, null) }
                            else -> Unit
                        }
                    }

                    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { if (cont.isActive) cont.resume(null) }
                })
                cont.invokeOnCancellation { socket.cancel() }
            }
        }
    }
}
