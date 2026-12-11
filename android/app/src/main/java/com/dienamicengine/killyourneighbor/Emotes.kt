package com.dienamicengine.killyourneighbor

/** The one-tap reactions. The ids are the server's (EMOTES in rooms.py); the picture and the words are drawn here. */
data class Emote(val id: String, val icon: String, val label: String)

object Emotes {
    val ALL = listOf(
        Emote("clap", "👏", "Nice one"),
        Emote("wince", "😬", "Ouch"),
        Emote("toast", "🍞", "You’re toast"),
        Emote("laugh", "😂", "Ha!"),
        Emote("angel", "😇", "Who, me?"),
        Emote("fire", "🔥", "On fire"),
        Emote("zzz", "😴", "Hurry up"),
        Emote("gg", "🤝", "Good game"),
    )

    fun find(id: String) = ALL.firstOrNull { it.id == id }
}

/** A reaction currently showing: [seat] is null before seats are dealt, so [name] says who. [id] tells two of the same kind apart. */
data class Reaction(val id: Long, val seat: Int?, val name: String, val emote: Emote)
