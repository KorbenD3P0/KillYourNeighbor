package com.dienamicengine.killyourneighbor

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * One WebSocket to the game server. Sends [first] when it opens and, if the line drops, reconnects with
 * backoff using whatever [reconnectMessage] returns (a "rejoin" with the saved token), so a phone that
 * loses signal slips back into its seat on its own.
 */
class KynConnection(
    private val scope: CoroutineScope,
    private val url: String = DEFAULT_URL,
    private val origin: String = DEFAULT_ORIGIN,
    private val reconnectMessage: () -> JSONObject?,
    private val client: OkHttpClient = OkHttpClient.Builder().pingInterval(25, TimeUnit.SECONDS).build(),
) {
    private val _messages = MutableSharedFlow<ServerMessage>(extraBufferCapacity = 64)
    val messages: SharedFlow<ServerMessage> = _messages
    private val _connected = MutableStateFlow(false)
    val connected: StateFlow<Boolean> = _connected
    /** True while we want a connection and do not have one (shows "Reconnecting…"). */
    private val _reconnecting = MutableStateFlow(false)
    val reconnecting: StateFlow<Boolean> = _reconnecting

    private var socket: WebSocket? = null
    private var first: JSONObject? = null
    private var want = false
    private var retry: Job? = null
    private var delayMs = 1000L
    private var generation = 0

    @Synchronized fun connect(firstMessage: JSONObject) {
        first = firstMessage
        want = true
        open()
    }

    @Synchronized fun send(msg: JSONObject): Boolean = socket?.send(msg.toString()) ?: false

    @Synchronized fun close() {
        want = false
        retry?.cancel()
        generation++
        socket?.close(1000, null)
        socket = null
        _connected.value = false
        _reconnecting.value = false
    }

    /** Test hook: behave as if the line just dropped. */
    internal fun dropForTest() { socket?.cancel() }

    private fun open() {
        retry?.cancel()
        socket?.cancel()
        val gen = ++generation
        val request = Request.Builder().url(url).header("Origin", origin).build()
        socket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (gen != generation) return
                delayMs = 1000L
                _connected.value = true
                _reconnecting.value = false
                first?.let { webSocket.send(it.toString()) }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (gen != generation) return
                val msg = try { ServerMessage.parse(text) } catch (e: Exception) { return }
                // the server ends the session on purpose with these; the socket closing afterwards must not trigger a reconnect
                if (msg is ServerMessage.Kicked || msg is ServerMessage.Closed || msg is ServerMessage.Left || msg is ServerMessage.Replaced) {
                    synchronized(this@KynConnection) { want = false }
                }
                _messages.tryEmit(msg)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = dropped(gen)
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = dropped(gen)
        })
    }

    @Synchronized private fun dropped(gen: Int) {
        if (gen != generation) return
        socket = null
        _connected.value = false
        if (!want) return
        _reconnecting.value = true
        // from now on, come back as the player we were
        reconnectMessage()?.let { first = it }
        retry = scope.launch {
            delay(delayMs)
            delayMs = minOf(delayMs * 2, 10_000L)
            synchronized(this@KynConnection) { if (want) open() }
        }
    }

    companion object {
        const val DEFAULT_URL = "wss://play.dienamic-engine.com/ws"
        /** The server only accepts connections from the site's own origins; the app presents the site's. */
        const val DEFAULT_ORIGIN = "https://dienamic-engine.com"
    }
}
