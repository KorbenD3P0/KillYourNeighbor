package com.dienamicengine.killyourneighbor

import org.json.JSONArray
import org.json.JSONObject

/** A seat this phone holds in a game: enough to rejoin it. [token] is private to this device. */
data class SavedGame(val code: String, val token: String, val name: String, val usedAt: Long)

/** The little bit of storage [SavedGames] needs, so tests can use a map instead of SharedPreferences. */
interface KeyValue {
    fun get(key: String): String?
    fun put(key: String, value: String?)      // null removes
}

/**
 * Every game this phone has a seat in, most recently used first. A person can be in several at once
 * (a few "take your time" games, say), so this replaces the single remembered session.
 */
class SavedGames(private val store: KeyValue, private val now: () -> Long = System::currentTimeMillis) {
    fun all(): List<SavedGame> {
        migrateLegacy()
        val raw = store.get(KEY) ?: return emptyList()
        return try {
            val a = JSONArray(raw)
            List(a.length()) { a.getJSONObject(it) }.map { SavedGame(it.getString("code"), it.getString("token"), it.optString("name"), it.optLong("usedAt")) }
        } catch (e: Exception) { emptyList() }      // damaged data must never stop the app opening
    }

    fun find(code: String): SavedGame? = all().firstOrNull { it.code == code }

    /** Remember (or refresh) a seat and move it to the top of the list. Keeps at most [MAX] games. */
    fun save(code: String, token: String, name: String) =
        write(listOf(SavedGame(code, token, name, now())) + all().filter { it.code != code })

    /** Move a game to the top without changing it, e.g. when it is opened. */
    fun touch(code: String) = find(code)?.let { save(it.code, it.token, it.name) }

    fun remove(code: String) = write(all().filter { it.code != code })

    private fun write(list: List<SavedGame>) {
        val a = JSONArray()
        list.take(MAX).forEach { a.put(JSONObject().put("code", it.code).put("token", it.token).put("name", it.name).put("usedAt", it.usedAt)) }
        store.put(KEY, a.toString())
    }

    /** Older versions kept one game under "code" and "token". Adopt it once, then forget those keys. */
    private fun migrateLegacy() {
        val code = store.get("code") ?: return
        val token = store.get("token")
        store.put("code", null); store.put("token", null)
        if (token == null) return
        val existing = store.get(KEY)?.let { try { JSONArray(it).length() } catch (e: Exception) { 0 } } ?: 0
        if (existing == 0) write(listOf(SavedGame(code, token, store.get("name") ?: "", now())))
    }

    companion object {
        const val KEY = "games"
        const val MAX = 20        // the server answers at most this many in one lookup
    }
}
