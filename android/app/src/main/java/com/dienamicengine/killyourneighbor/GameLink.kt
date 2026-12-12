package com.dienamicengine.killyourneighbor

/** The parts of a game link: https://dienamic-engine.com/kyn/?code=ABCD[&key=...][&back=...] */
data class GameLink(val code: String, val key: String?, val back: String?)

/**
 * Reads a link a person pasted. Accepts the whole URL, just the part after the "?", or a link with other text
 * around it (a chat message, say). Returns null if there is no game code in it.
 */
fun parseGameLink(text: String): GameLink? {
    val url = Regex("""https?://\S+""").find(text)?.value ?: text.trim()
    val query = url.substringAfter('?', "").substringBefore('#')
    if (query.isEmpty()) return null
    val params = query.split('&').mapNotNull {
        val i = it.indexOf('=')
        if (i <= 0) null else it.substring(0, i) to java.net.URLDecoder.decode(it.substring(i + 1), "UTF-8")
    }.toMap()
    val code = (params["code"] ?: return null).filter { !it.isWhitespace() }.uppercase()
    if (code.isEmpty() || code.length > 24) return null
    return GameLink(code, params["key"]?.trim()?.ifEmpty { null }, params["back"]?.trim()?.ifEmpty { null })
}

/**
 * The transfer code in a link made by "Send to my phone" on the website (https://dienamic-engine.com/kyn/?transfer=ABCDEFGH), or null
 * if there is none or it cannot be a code. Only letters and digits are kept, as on the website.
 */
fun parseTransferCode(raw: String?): String? {
    val code = (raw ?: return null).filter { it.isLetterOrDigit() && it.code < 128 }.uppercase()
    return code.takeIf { it.length in 6..12 }
}
