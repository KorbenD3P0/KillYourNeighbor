package com.dienamicengine.killyourneighbor

/** The one-line status a game card shows, from the server's summary. Null summary means we have not heard yet. */
fun GameSummary?.statusText(): String = when {
    this == null -> "Checking…"
    gone -> "Ended"
    yourTurn -> "Your turn"
    stage == "lobby" -> "Waiting to start"
    stage == "round_over" -> "Round over"
    stage == "match_over" -> "Match over"
    turnName != null -> "Waiting on $turnName"
    else -> "In progress"
}

/** "Round 3 · you 120/300 · 2 wins": the second line of a game card. */
fun GameSummary.scoreText(): String {
    if (stage == "lobby") return "${names.size} in the lobby"
    val parts = mutableListOf("Round $round")
    if (total != null && losingScore > 0) parts += "you ${total}/$losingScore"
    if (wins != null && wins > 0) parts += if (wins == 1) "1 win" else "$wins wins"
    return parts.joinToString(" · ")
}

/** Games waiting on you come first; otherwise the list keeps its most-recently-used order. */
fun List<GameRow>.byUrgency(): List<GameRow> = sortedByDescending { it.summary?.yourTurn == true }
