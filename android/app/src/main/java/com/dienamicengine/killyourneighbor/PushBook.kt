package com.dienamicengine.killyourneighbor

import org.json.JSONArray
import org.json.JSONObject

/**
 * What this phone has told the server about notifications: whether the person turned them on, and which games are registered for the
 * current Firebase token. When Firebase hands out a new token, nothing counts as registered any more and every game is registered again.
 */
class PushBook(private val store: KeyValue) {
    fun enabled(): Boolean = store.get(ENABLED) == "on"
    fun setEnabled(on: Boolean) = store.put(ENABLED, if (on) "on" else "off")

    private fun read(): Pair<String?, MutableSet<String>> {
        val raw = store.get(REGISTERED) ?: return null to mutableSetOf()
        return try {
            val o = JSONObject(raw)
            val a = o.optJSONArray("codes") ?: JSONArray()
            o.optString("token").takeIf { it.isNotEmpty() } to (0 until a.length()).mapTo(mutableSetOf()) { a.getString(it) }
        } catch (e: Exception) { null to mutableSetOf() }       // damaged data just means "register again"
    }

    private fun write(token: String?, codes: Set<String>) =
        store.put(REGISTERED, JSONObject().put("token", token ?: "").put("codes", JSONArray(codes.sorted())).toString())

    /** Of these games, the ones not yet registered for [token]. */
    fun pending(token: String, codes: List<String>): List<String> {
        val (t, done) = read()
        return if (t != token) codes else codes.filter { it !in done }
    }

    fun markRegistered(token: String, code: String) {
        val (t, done) = read()
        val base = if (t == token) done else mutableSetOf()
        base.add(code)
        write(token, base)
    }

    fun markGone(code: String) {
        val (t, done) = read()
        if (done.remove(code)) write(t, done)
    }

    /** The token and games last registered, so they can be unregistered when notifications are turned off. */
    fun registered(): Pair<String?, Set<String>> = read()

    fun clearRegistered() = store.put(REGISTERED, null)

    companion object {
        const val ENABLED = "push"
        const val REGISTERED = "push-reg"
    }
}
