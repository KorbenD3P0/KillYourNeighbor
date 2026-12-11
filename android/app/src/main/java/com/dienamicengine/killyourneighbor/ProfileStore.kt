package com.dienamicengine.killyourneighbor

import org.json.JSONObject

/** The profile this phone is signed in to. [secret] is private: it is the login, and part of the recovery code. */
data class SavedProfile(val id: String, val secret: String, val name: String) {
    /** One string a person can write down, or type into another device, to get this profile back. */
    val recoveryCode: String get() = "$id-$secret"
}

class ProfileStore(private val store: KeyValue) {
    fun get(): SavedProfile? {
        val raw = store.get(KEY) ?: return null
        return try {
            val o = JSONObject(raw)
            SavedProfile(o.getString("id"), o.getString("secret"), o.optString("name"))
        } catch (e: Exception) { null }       // damaged data just means "not signed in"
    }

    fun save(p: SavedProfile) = store.put(KEY, JSONObject().put("id", p.id).put("secret", p.secret).put("name", p.name).toString())

    fun rename(name: String) = get()?.let { save(it.copy(name = name)) }

    fun clear() = store.put(KEY, null)

    companion object { const val KEY = "profile" }
}

/** Splits a typed or pasted recovery code ("ID-SECRET") into its parts; spaces and line breaks are ignored. Null if it is not one. */
fun parseRecoveryCode(text: String): Pair<String, String>? {
    val t = text.filter { !it.isWhitespace() }
    val i = t.indexOf('-')
    if (i != 8) return null
    val id = t.substring(0, i).uppercase()
    val secret = t.substring(i + 1)
    if (!id.all { it in "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" } || secret.length < 16 || !secret.all { it.isLetterOrDigit() || it == '-' || it == '_' }) return null
    return id to secret
}
