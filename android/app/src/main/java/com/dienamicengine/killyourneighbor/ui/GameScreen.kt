package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.dienamicengine.killyourneighbor.Card as PlayCard
import com.dienamicengine.killyourneighbor.GameState
import com.dienamicengine.killyourneighbor.Emotes
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.Reaction
import com.dienamicengine.killyourneighbor.UiState

private val SUIT_ORDER = listOf("Spades", "Hearts", "Clubs", "Diamonds")
private val FACE_ORDER = listOf("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")
private fun sortKey(c: PlayCard) = if (c.isJoker) 1000 else SUIT_ORDER.indexOf(c.suit) * 20 + FACE_ORDER.indexOf(c.face)

@Composable
fun GameScreen(ui: UiState, vm: GameViewModel, onOpenChat: () -> Unit, modifier: Modifier = Modifier) {
    val s = ui.game ?: return
    Column(modifier) {
        Header(ui, s, vm, onOpenChat)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Seats(s, vm, ui.reactions)
            TableCenter(s)
            if (s.view.phase == "choose_suit" && s.myTurn) SuitPicker(s, vm)
            if (!s.playing) Results(s, vm)
            InvitePanel(s, vm)
            TakeoverPanel(s, vm)
            HostTools(s, vm)
            if (s.slow && s.seat != null) PushPanel(ui, vm)
            if (s.slow && s.seat != null) ReturnLink(vm)
            Log(ui.log)
            Rules(s)
        }
        if (s.seat != null) { ReactionBar(s, vm); HandBar(s, vm) }
    }
}

@Composable
private fun Header(ui: UiState, s: GameState, vm: GameViewModel, onOpenChat: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    var confirmLeave by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("Code ${s.code} · Round ${s.round}", fontWeight = FontWeight.Bold)
            Text(
                (if (s.slow) "Take your time${if (s.turnLimit > 0) " · ${s.turnLimit} h per turn" else ""} · " else "") +
                    "Lose at ${s.losingScore} · ${s.decks} ${if (s.decks == 1) "deck" else "decks"}",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        IconButton(onOpenChat) {
            BadgedBox(badge = { if (ui.unread > 0) Badge { Text(ui.unread.toString()) } }) {
                Icon(Icons.Filled.Chat, contentDescription = if (ui.unread > 0) "Table talk, ${ui.unread} new" else "Table talk")
            }
        }
        Box {
            IconButton({ menu = true }) { Icon(Icons.Filled.MoreVert, contentDescription = "Menu") }
            DropdownMenu(menu, { menu = false }) {
                DropdownMenuItem(text = {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("Pop-ups"); Switch(ui.popupsOn, { vm.setPopups(it) })
                    }
                }, onClick = { vm.setPopups(!ui.popupsOn) })
                DropdownMenuItem(text = { Text("My games") }, onClick = { menu = false; vm.toTitle() })
                DropdownMenuItem(text = { Text("Leave game") }, onClick = { menu = false; confirmLeave = true })
            }
        }
    }
    if (confirmLeave) {
        AlertDialog(
            onDismissRequest = { confirmLeave = false },
            title = { Text("Leave this game?") },
            text = { Text(if (s.slow) "A CPU takes your seat and you can’t come back. (To just take a break, choose My games instead and the game waits for you.)"
                          else "A CPU takes your seat for the rest of the game.") },
            confirmButton = { TextButton({ confirmLeave = false; vm.leave() }) { Text("Leave", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ confirmLeave = false }) { Text("Stay") } },
        )
    }
}

/**
 * Positions 0 until [n] (0 = first in turn order) in the order they are laid out in two columns, so the turn order
 * reads as a loop: 1 2 / 4 3 (six players: 1 2 / 6 3 / 5 4).
 */
internal fun circleOrder(n: Int): List<Int> {
    val half = n / 2
    val left = listOf(0) + (n - 1 downTo half + 1).toList()   // 0, then back up the left column
    val right = (1..half).toList()                           // down the right column
    return (0 until left.size).flatMap { r -> listOfNotNull(left[r], right.getOrNull(r)) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Seats(s: GameState, vm: GameViewModel, reactions: List<Reaction>) {
    val me = s.seat
    val n = s.names.size
    val order = circleOrder(n).map { ((me ?: 0) + it) % n }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), maxItemsInEachRow = 2) {
        order.forEach { seat ->
            val turn = s.playing && s.view.turn == seat
            Card(
                Modifier.weight(1f).padding(0.dp),
                border = BorderStroke(if (turn) 3.dp else 1.dp, if (turn) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
            ) {
                Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(s.names[seat] + if (seat == me) " (you)" else "", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                        reactions.lastOrNull { it.seat == seat }?.let { ReactionBubble(it, 26) }
                    }
                    val tags = buildList {
                        if (s.cpu[seat]) add("CPU")
                        if (seat in s.open) add("not joined yet")
                        else if (!s.cpu[seat] && !s.connected[seat]) add(if (s.slow) "away" else "reconnecting")
                        if (turn) add("TURN")
                        if (s.playing && seat in s.view.calledOut) add("must draw")
                        if (s.playing && seat in s.view.knocked) add("knocked ✓")
                    }
                    if (tags.isNotEmpty()) Text(tags.joinToString(" · "), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                    val count = s.view.handCounts[seat]
                    Text("$count ${if (count == 1) "card" else "cards"} · ${s.totals[seat]} pts · ${s.wins[seat]} ${if (s.wins[seat] == 1) "win" else "wins"}",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    MiniHand(count)
                    if (me != null && seat != me) {
                        OutlinedButton({ vm.callOut(seat) }, enabled = s.playing, contentPadding = ButtonDefaults.TextButtonContentPadding) {
                            Text("Did not knock")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TableCenter(s: GameState) {
    val v = s.view
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(14.dp).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val status = when {
                !s.playing -> if (s.stage == "match_over") "Match over!" else "Round over!"
                v.phase == "choose_suit" -> if (s.myTurn) "You played a Jack. Choose the new suit." else "${s.names[v.turn]} is choosing a suit…"
                s.myTurn -> "Your turn. Play a highlighted card, or draw."
                s.slow && !s.cpu[v.turn] && v.turn in s.open -> "${s.names[v.turn]} hasn’t joined yet. The game waits for them."
                s.slow && !s.cpu[v.turn] && !s.connected[v.turn] -> "${s.names[v.turn]}’s turn. They’re away, so the game waits for them."
                else -> "${s.names[v.turn]}’s turn."
            }
            Text(status, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            s.turnSecondsLeft?.let { secs ->
                if (s.playing) Text("Time left for this turn: " + when {
                    secs >= 3600 -> "${secs / 3600} h ${secs % 3600 / 60} min"; secs >= 60 -> "${secs / 60} min"; else -> "under a minute"
                } + ". After that a CPU plays it.", style = MaterialTheme.typography.bodySmall)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(24.dp), verticalAlignment = Alignment.Bottom) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("Draw pile", style = MaterialTheme.typography.labelSmall)
                    CardBack(64.dp)
                    Text("${v.deckCount} left", style = MaterialTheme.typography.labelSmall)
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("Top card", style = MaterialTheme.typography.labelSmall)
                    PlayingCard(v.top, width = 88.dp)
                }
            }
            Text(
                (if (v.currentSuit == "none") "No suit in play" else "Suit in play: ${PlayCard("", v.currentSuit).suitSymbol} ${v.currentSuit}") +
                    "   ·   " + if (v.direction == 1) "↻ Clockwise" else "↺ Counter-clockwise",
                style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold,
            )
            if (s.playing && v.pendingDraw > 0) {
                Surface(color = Color(0xFFFFE8B3), contentColor = Color(0xFF3D2A00), shape = RoundedCornerShape(10.dp)) {
                    Text(
                        if (s.myTurn) "${v.pendingDraw} cards owed! Play a ${v.penaltyFace} to stack it, or draw ${v.pendingDraw}."
                        else "${s.names[v.turn]} must stack a ${v.penaltyFace} or draw ${v.pendingDraw}.",
                        Modifier.padding(10.dp).fillMaxWidth(),
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SuitPicker(s: GameState, vm: GameViewModel) {
    Panel("Choose the new suit") {
        // a plain Row cannot wrap: on a narrow phone the fourth button (Spades) was squeezed to a sliver
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            s.view.legalSuits.forEach { suit ->
                Button({ vm.chooseSuit(suit) }) { Text("${PlayCard("", suit).suitSymbol} $suit") }
            }
        }
    }
}

@Composable
private fun Results(s: GameState, vm: GameViewModel) {
    val v = s.view
    Panel(
        if (s.stage == "match_over")
            "Match over! ${s.losers.joinToString { s.names[it] }} reached ${s.losingScore} points. ${s.matchWinners.joinToString { s.names[it] }} won with the lowest total."
        else "${v.winner?.let { s.names[it] } ?: "Nobody"} won the round."
    ) {
        Row(Modifier.fillMaxWidth()) {
            Text("Player", Modifier.weight(2f), fontWeight = FontWeight.Bold)
            Text("Round", Modifier.weight(1f), fontWeight = FontWeight.Bold)
            Text("Total", Modifier.weight(1f), fontWeight = FontWeight.Bold)
            Text("Wins", Modifier.weight(1f), fontWeight = FontWeight.Bold)
        }
        HorizontalDivider()
        s.names.forEachIndexed { seat, name ->
            Row(Modifier.fillMaxWidth()) {
                Text(name + if (seat == v.winner) " ★" else "", Modifier.weight(2f), fontWeight = if (seat == v.winner) FontWeight.Bold else FontWeight.Normal)
                Text("+${s.roundPoints?.getOrNull(seat) ?: 0}", Modifier.weight(1f))
                Text(s.totals[seat].toString(), Modifier.weight(1f), color = if (seat in s.losers) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
                Text(s.wins[seat].toString(), Modifier.weight(1f))
            }
        }
        val canMove = s.host || (s.slow && s.seat != null)
        if (s.stage == "round_over" && canMove) Button(vm::nextRound, Modifier.fillMaxWidth()) { Text("Next round") }
        if (s.stage == "match_over" && canMove) Button(vm::rematch, Modifier.fillMaxWidth()) { Text(if (s.slow) "Play again" else "Play again (back to lobby)") }
        if (!canMove) Text("Waiting for the host…", style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun InvitePanel(s: GameState, vm: GameViewModel) {
    if (!(s.slow && s.host && s.invites.isNotEmpty())) return
    val ctx = LocalContext.current
    Panel("Invite people") {
        Text("Send one link to everyone. Each person who opens it takes the next open seat, in the order they arrive. " +
            "Anyone who gets the link can take a seat, so share it only with people you want to play.", style = MaterialTheme.typography.bodySmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button({ s.shareKey?.let { shareText(ctx, "Join my Kill Your Neighbor game: " + vm.inviteLink(s.code, it), "Invite friends") } }) { Text("Share the link") }
            OutlinedButton({ vm.reissue("share") }) { Text("New link") }
        }
        s.invites.forEach { (seat, key) ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(s.names[seat], Modifier.weight(1f))
                TextButton({ shareText(ctx, "Your seat in my Kill Your Neighbor game: " + vm.inviteLink(s.code, key), "Invite one person") }) { Text("Personal link") }
                TextButton({ vm.kick(seat) }) { Text("Make CPU") }
            }
        }
    }
}

@Composable
private fun TakeoverPanel(s: GameState, vm: GameViewModel) {
    if (!(s.host && s.takeovers.isNotEmpty())) return
    val ctx = LocalContext.current
    Panel("Let a friend replace a CPU") {
        Text("Send this link to someone who wants in. They take the CPU’s seat mid-game, with its current cards, points and wins. The link works once.",
            style = MaterialTheme.typography.bodySmall)
        s.takeovers.forEach { (seat, key) ->
            Column {
                Text("${s.names[seat]} · ${s.totals[seat]} pts · ${s.wins[seat]} ${if (s.wins[seat] == 1) "win" else "wins"}", fontWeight = FontWeight.SemiBold)
                var qr by remember { mutableStateOf(false) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button({ shareText(ctx, "Take over a seat in my Kill Your Neighbor game: " + vm.inviteLink(s.code, key), "Replace a CPU") }) { Text("Share link") }
                    OutlinedButton({ qr = true }) { Text("QR code") }
                    OutlinedButton({ vm.renewTakeover(seat) }) { Text("New link") }
                }
                if (qr) QrDialog("Take over ${s.names[seat]}’s seat", vm.inviteLink(s.code, key)) { qr = false }
            }
        }
    }
}

@Composable
private fun HostTools(s: GameState, vm: GameViewModel) {
    if (!(s.slow && s.host)) return
    val me = s.seat
    val others = s.names.indices.filter { it != me && !s.cpu[it] && it !in s.open }
    val awayTurn = s.playing && s.view.turn != me && !s.cpu[s.view.turn]
    if (!awayTurn && others.isEmpty()) return
    Panel("Host tools") {
        if (awayTurn) OutlinedButton(vm::skipTurn) { Text("Have a CPU play ${s.names[s.view.turn]}’s turn now") }
        others.forEach { seat ->
            var ask by remember { mutableStateOf(false) }
            OutlinedButton({ ask = true }) { Text("Reset ${s.names[seat]}’s seat link") }
            if (ask) AlertDialog(
                onDismissRequest = { ask = false }, title = { Text("Reset this seat?") },
                text = { Text("Sign ${s.names[seat]} out and make a new invite link for this seat? Whoever opens the new link will see this hand.") },
                confirmButton = { TextButton({ ask = false; vm.reissue(seat) }) { Text("Reset") } },
                dismissButton = { TextButton({ ask = false }) { Text("Cancel") } },
            )
        }
    }
}

@Composable
private fun Log(lines: List<String>) {
    Text("What just happened", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
    Surface(shape = RoundedCornerShape(10.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        // a box of its own that scrolls through the whole round, newest line first
        Column(Modifier.fillMaxWidth().heightIn(max = 220.dp).verticalScroll(rememberScrollState()).padding(10.dp)
            .semantics { liveRegion = LiveRegionMode.Polite }) {
            if (lines.isEmpty()) Text("Nothing yet.", style = MaterialTheme.typography.bodySmall)
            lines.reversed().forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
        }
    }
}

@Composable
private fun Rules(s: GameState) {
    var open by remember { mutableStateOf(false) }
    Column {
        TextButton({ open = !open }) { Text(if (open) "Hide rules" else "Show rules") }
        if (open) Panel {
            listOf(
                "Play a card that matches the suit in play or the top card’s face. If you can’t (or don’t want to), draw and your turn ends. First to empty their hand wins the round, but if your last card is a 2 or Joker you are not out until its penalty is settled: if someone stacks it back onto you, you draw it and play on.",
                "2: next player draws 2, unless they stack another 2 (penalties add up).",
                "4: skips the next player.",
                "King: reverses the direction of play (with only two players it skips the other player, like a 4).",
                "Jack: goes on anything; you choose the new suit.",
                "Joker: goes on anything; next player draws 5, unless they stack a Joker.",
                "Knock: when you play down to 1 card, press Knock before the next player plays or draws. If someone reaches 1 card and doesn’t knock, press “Did not knock” on their name before they take their next turn. A successful call-out means their next turn is draw-only. If you knock and are then skipped before your next turn, that turn is draw-only too. Calling out someone who did knock, or knocking with more than 1 card, is free the first time in a round and costs you a penalty card each time after that.",
                if (s.startEffects) "Starting card: the card turned over to start has its effect (a 2 or Joker puts the usual penalty on the first player, a 4 skips them, a King reverses play, a Jack lets the first player choose the suit)."
                else "Starting card: the card turned over to start has no effect.",
                "Points left in your hand: 2–9 = 5, 10/J/Q/K = 10, Ace = 40, Joker = 50. Reach ${s.losingScore} and you lose the match.",
            ).forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
        }
    }
}

@Composable
private fun HandBar(s: GameState, vm: GameViewModel) {
    val v = s.view
    val myTurn = s.myTurn
    Surface(tonalElevation = 6.dp, shadowElevation = 8.dp, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.navigationBarsPadding().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Your hand (${v.hand.size})", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                OutlinedButton({ vm.knock() }, enabled = s.playing) { Text("Knock") }
                Button({ vm.draw() }, enabled = myTurn && v.phase == "play") { Text(if (v.pendingDraw > 0) "Draw ${v.pendingDraw}" else "Draw a card") }
            }
            val sorted = v.hand.withIndex().sortedBy { sortKey(it.value) }
            LazyRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 12.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(sorted, key = { it.index }) { (i, card) ->
                    val ok = myTurn && v.phase == "play" && i in v.legal
                    PlayingCard(card, width = 62.dp, legal = ok, onClick = if (ok) ({ vm.play(i) }) else null)
                }
            }
        }
    }
}

@Composable
private fun ReturnLink(vm: GameViewModel) {
    val ctx = LocalContext.current
    var open by remember { mutableStateOf(false) }
    Column {
        TextButton({ open = !open }) { Text("Coming back later") }
        if (open) Panel {
            Text("Close the app whenever you like. The game waits for you, and this phone will bring you straight back. " +
                "To return from another phone or the website, share your personal link with yourself and keep it private: anyone who has it can play your hand.",
                style = MaterialTheme.typography.bodySmall)
            OutlinedButton({ vm.returnLink()?.let { shareText(ctx, it, "My personal link") } }) { Text("Copy my personal link") }
        }
    }
}

/** A reaction drawn next to the sender's name. The whole thing is one announcement for a screen reader: "Bo: Nice one". */
@Composable
fun ReactionBubble(r: Reaction, size: Int) {
    androidx.compose.material3.Surface(
        shape = RoundedCornerShape(50), color = MaterialTheme.colorScheme.primaryContainer,
        modifier = Modifier.semantics(mergeDescendants = true) { contentDescription = "${r.name}: ${r.emote.label}"; liveRegion = LiveRegionMode.Polite },
    ) {
        Text(r.emote.icon, fontSize = size.sp, modifier = Modifier.padding(horizontal = 10.dp, vertical = 2.dp))
    }
}

/** One-tap reactions for seated players, pinned above the hand so they are always in reach. Greyed out while chat is off or you are muted. */
@Composable
private fun ReactionBar(s: GameState, vm: GameViewModel) {
    val blocked = s.chatOff || s.youMuted
    LazyRow(
        Modifier.fillMaxWidth().padding(vertical = 4.dp), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        if (blocked) item { Text("Reactions are off right now.", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        else items(Emotes.ALL) { e ->
            OutlinedButton(
                { vm.react(e.id) }, contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 12.dp, vertical = 2.dp),
                modifier = Modifier.semantics { contentDescription = "React: ${e.label}" },
            ) { Text(e.icon, fontSize = 22.sp) }
        }
    }
}
