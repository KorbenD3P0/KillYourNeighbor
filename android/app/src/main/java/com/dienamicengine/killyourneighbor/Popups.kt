package com.dienamicengine.killyourneighbor

import kotlin.random.Random

enum class PopupKind { OWED, PENALTY, BUSTED, FREE, SKIP, REVERSE }

/** A smack-talk overlay: what to show when something happens at the table. */
data class Popup(val kind: PopupKind, val icon: String, val title: String, val text: String, val quip: String)

/** Works out which overlays a state update deserves. Mirrors the website's popups.js so the two feel the same. */
object Popups {
    private val OWED = listOf("Somebody’s about to have a bad day.", "Stack it or snack on it.", "Pass the pain along!", "Bold of you to leave that on the table.")
    private val EAT = listOf("Hope you were hungry.", "Dessert is served.", "Your hand just got a promotion.", "That’s a lot of cards. Good luck sorting them.")
    private val FALSE_KNOCK = listOf("Knock knock. Nobody’s home!", "Eager, aren’t we?", "Counting is hard, we get it.")
    private val FALSE_CALL = listOf("Cried wolf, got a card.", "Objection overruled!", "Detective work needs evidence.")
    private val FREE = listOf("Consider it a warm-up.", "Do that again and it costs you.", "The first one’s on the house.")
    private val BUSTED = listOf("Caught red-handed!", "Knock first, play later.", "The table is watching, you know.")
    private val SKIP = listOf("Sit this one out, champ.", "Legal, but rude.", "Go get a snack. We’ll wait.")
    private val REVERSE = listOf("Plot twist!", "Round we go, the other way.", "Somebody’s dodging a bullet.")

    private fun cards(n: Int) = "$n ${if (n == 1) "card" else "cards"}"

    /** [me] is this player's seat, or null for a watcher. At most [limit] overlays come back. */
    fun build(s: GameState, me: Int?, rnd: Random = Random, limit: Int = 3): List<Popup> {
        val events = s.events
        val v = s.view
        val names = s.names
        val n = names.size
        val out = ArrayList<Popup>()

        fun who(seat: Int) = if (seat == me) "You" else names[seat]
        fun verb(seat: Int, you: String, other: String) = if (seat == me) you else other
        fun add(kind: PopupKind, icon: String, title: String, text: String, pool: List<String>) {
            out += Popup(kind, icon, title, text, pool[rnd.nextInt(pool.size)])
        }

        // a state that replays a whole round (rejoining, or a late join) is not news
        val hasStart = events.any { it.kind == "start" }
        if (hasStart && events.any { it.kind == "play" || it.kind == "draw" }) return emptyList()

        if (hasStart && v.pendingDraw > 0 && events.none { it.kind == "penalty" }) {
            add(PopupKind.OWED, "💥", "+${v.pendingDraw}!",
                "${who(v.turn)} ${verb(v.turn, "start", "starts")} the round owing ${cards(v.pendingDraw)}: " +
                    "${verb(v.turn, "stack", "must stack")} a ${v.penaltyFace} or draw.", OWED)
        }

        var lastPlay: GameEvent? = null
        events.forEachIndexed { i, e ->
            val later = events.subList(i + 1, events.size)
            val seat = e.seat
            when (e.kind) {
                "play" -> lastPlay = e
                "penalty" -> {
                    // if somebody already had to pay it in this same update, the draw pop-up says everything
                    if (later.none { it.kind == "draw" && it.reason == null && it.count >= 2 }) {
                        add(PopupKind.OWED, "💥", "+${e.count}!", "${who(v.turn)} must stack a ${e.face} or draw ${e.count}.", OWED)
                    }
                }
                "draw" -> if (seat != null) when {
                    e.reason == "false_knock" -> add(PopupKind.PENALTY, "🚪", "Knocked too soon!",
                        "${who(seat)} knocked with more than one card and ${verb(seat, "draw", "draws")} a penalty card.", FALSE_KNOCK)
                    e.reason == "false_callout" -> add(PopupKind.PENALTY, "🤥", "False alarm!",
                        "${who(seat)} called out someone who did knock, and ${verb(seat, "draw", "draws")} a penalty card.", FALSE_CALL)
                    e.count >= 2 -> add(PopupKind.PENALTY, "🍽️", "${who(seat)} ${verb(seat, "eat", "eats")} ${e.count}!",
                        "${who(seat)} couldn’t stack it, so ${verb(seat, "you draw", "they draw")} ${cards(e.count)}.", EAT)
                }
                "knock" -> if (seat != null && e.bad && e.free) add(PopupKind.FREE, "🆓", "Free pass!",
                    "${who(seat)} knocked with more than one card. The first time is free; the next one costs a card.", FREE)
                "callout" -> if (seat != null && e.target != null) {
                    if (e.ok) add(PopupKind.BUSTED, "🚨", "BUSTED!",
                        "${names[e.target]} forgot to knock and ${who(seat)} ${verb(seat, "caught", "caught")} them. " +
                            "${if (e.target == me) "Your" else "Their"} next turn is draw-only.", BUSTED)
                    else if (e.free) add(PopupKind.FREE, "🆓", "False alarm, free pass!",
                        "${who(seat)} called out someone who did knock. The first time is free; the next one costs a card.", FREE)
                }
                "skip" -> {
                    val lp = lastPlay
                    if (lp?.seat != null && n > 0 && v.direction != 0) {
                        val skipped = (((lp.seat + v.direction) % n) + n) % n
                        add(PopupKind.SKIP, "⛔", "Skipped!", "${who(skipped)} ${verb(skipped, "lose", "loses")} a turn.", SKIP)
                    } else add(PopupKind.SKIP, "⛔", "Skipped!", "The next player loses a turn.", SKIP)
                }
                "skip_draw" -> if (seat != null) add(PopupKind.SKIP, "✋", "Must draw!",
                    "${who(seat)} knocked and got skipped. ${if (seat == me) "Your" else "Their"} next turn is draw-only.", SKIP)
                "reverse" -> add(PopupKind.REVERSE, "🔄", "Reverse!", "Play changes direction.", REVERSE)
                "start_skip" -> if (seat != null) add(PopupKind.SKIP, "⛔", "Skipped!", "${who(seat)} ${verb(seat, "lose", "loses")} the first turn.", SKIP)
                "start_reverse" -> add(PopupKind.REVERSE, "🔄", "Reverse!", "The starting King turns play around.", REVERSE)
            }
        }
        return out.take(limit)
    }
}
