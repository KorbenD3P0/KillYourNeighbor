package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.dienamicengine.killyourneighbor.Card as PlayCard
import com.dienamicengine.killyourneighbor.GameState
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.Reaction
import com.dienamicengine.killyourneighbor.UiState

/** The "table screen": a game shown for everyone in the room to read at a glance, on a tablet or a phone cast to a TV. It has no hand and no controls. */

/** Keeps the display awake for as long as a table screen is showing. */
@Composable
private fun KeepAwake() {
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
}

@Composable
fun TableLobbyScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    val lobby = ui.lobby ?: return
    KeepAwake()
    Column(modifier.verticalScroll(rememberScrollState()).padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text("Kill Your Neighbor", fontSize = 40.sp, fontWeight = FontWeight.ExtraBold)
        Text("Join with this code", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(lobby.code, fontSize = 96.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 14.sp, color = MaterialTheme.colorScheme.primary, textAlign = TextAlign.Center)
        Text("Open dienamic-engine.com/kyn on your phone, or use the Kill Your Neighbor app.", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp)) {
            Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("At the table (${lobby.players.size + lobby.cpus} of ${lobby.maxPlayers})", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                lobby.players.forEach { p ->
                    Text(p.name + (if (p.host) "  ·  host" else "") + (if (!p.connected) "  ·  reconnecting" else ""), fontSize = 28.sp, fontWeight = FontWeight.SemiBold)
                }
                if (lobby.cpus > 0) Text("${lobby.cpus} CPU ${if (lobby.cpus == 1) "player" else "players"}", fontSize = 22.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("The host starts the game from their own device.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        StopWatching(vm)
    }
}

@Composable
private fun StopWatching(vm: GameViewModel) {
    OutlinedButton(vm::toTitle) { Text("Stop showing this game") }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TableGameScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    val s = ui.game ?: return
    KeepAwake()
    BoxWithConstraints(modifier.fillMaxSize()) {
        val wide = maxWidth >= 720.dp      // a tablet or a phone on its side: seats on the left, the table centre on the right
        val k = if (maxHeight < 520.dp) 0.62f else 1f      // a short landscape phone: shrink the cards so the table centre fits without scrolling
        val seatsPerRow = if (k < 1f || (s.names.size > 3 && maxWidth >= 960.dp)) 2 else 1      // very wide: two columns of seats, so four players fit beside the table centre
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Text("Code ${s.code}  ·  Round ${s.round}  ·  Lose at ${s.losingScore}", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (wide) {
                Row(horizontalArrangement = Arrangement.spacedBy(20.dp), modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.weight(1.1f), verticalArrangement = Arrangement.spacedBy(12.dp)) { TableSeats(s, ui.reactions, seatsPerRow) }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) { TableCenterBig(s, k); TableResults(s) }
                }
            } else {
                TableCenterBig(s, 1f)
                TableResults(s)
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { TableSeats(s, ui.reactions, 2) }
            }
            TableTalk(ui)
            StopWatching(vm)
        }
    }
}

/** One big card per seat: name, state tags, score line and the face-down cards left. [perRow] seats side by side. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TableSeats(s: GameState, reactions: List<Reaction>, perRow: Int) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp), maxItemsInEachRow = perRow) {
        (if (perRow == 2) circleOrder(s.names.size) else s.names.indices.toList()).forEach { seat ->
            val turn = s.playing && s.view.turn == seat
            Card(
                Modifier.weight(1f),
                border = BorderStroke(if (turn) 5.dp else 1.dp, if (turn) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
            ) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(s.names[seat], fontSize = 30.sp, fontWeight = FontWeight.ExtraBold, maxLines = 1, modifier = Modifier.weight(1f))
                        reactions.lastOrNull { it.seat == seat }?.let { ReactionBubble(it, 44) }      // big enough to read from across the room
                    }
                    val tags = buildList {
                        if (s.cpu[seat]) add("CPU")
                        if (seat in s.open) add("not joined yet")
                        else if (!s.cpu[seat] && !s.connected[seat]) add(if (s.slow) "away" else "reconnecting")
                        if (turn) add("TURN")
                        if (s.playing && seat in s.view.calledOut) add("called out: must draw")
                        if (s.playing && seat in s.view.knocked) add("knocked ✓")
                    }
                    if (tags.isNotEmpty()) Text(tags.joinToString(" · "), fontSize = 18.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                    val count = s.view.handCounts[seat]
                    Text("$count ${if (count == 1) "card" else "cards"}", fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
                    Text("${s.totals[seat]} pts · ${s.wins[seat]} ${if (s.wins[seat] == 1) "win" else "wins"}", fontSize = 20.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    MiniHand(count)
                }
            }
        }
    }
}

@Composable
private fun TableCenterBig(s: GameState, k: Float) {
    val v = s.view
    val status = when {
        !s.playing -> if (s.stage == "match_over") "Match over!" else "Round over!"
        v.phase == "choose_suit" -> "${s.names[v.turn]} is choosing a suit…"
        s.slow && !s.cpu[v.turn] && v.turn in s.open -> "${s.names[v.turn]} hasn’t joined yet"
        s.slow && !s.cpu[v.turn] && !s.connected[v.turn] -> "${s.names[v.turn]}’s turn (away)"
        else -> "${s.names[v.turn]}’s turn"
    }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding((20 * k).dp).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy((14 * k).dp)) {
            Text(status, fontSize = (34 * k).sp, fontWeight = FontWeight.ExtraBold, textAlign = TextAlign.Center, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            Row(horizontalArrangement = Arrangement.spacedBy(40.dp), verticalAlignment = Alignment.Bottom) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("Draw pile", fontSize = 18.sp)
                    CardBack((110 * k).dp)
                    Text("${v.deckCount} left", fontSize = 18.sp)
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("Top card", fontSize = 18.sp)
                    PlayingCard(v.top, width = (150 * k).dp)
                }
            }
            Text(if (v.currentSuit == "none") "No suit in play" else "Suit in play: ${PlayCard("", v.currentSuit).suitSymbol} ${v.currentSuit}",
                fontSize = (24 * k).sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            Text(if (v.direction == 1) "↻ Clockwise" else "↺ Counter-clockwise", fontSize = (20 * k).sp, textAlign = TextAlign.Center)
            if (s.playing && v.pendingDraw > 0) {
                Surface(color = Color(0xFFFFE8B3), contentColor = Color(0xFF3D2A00), shape = RoundedCornerShape(12.dp)) {
                    Text("${s.names[v.turn]} must stack a ${v.penaltyFace} or draw ${v.pendingDraw}.", Modifier.padding(14.dp).fillMaxWidth(), fontSize = 22.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                }
            }
        }
    }
}

/** Round and match results, shown between rounds. Everything here is public: nobody's cards are involved. */
@Composable
private fun TableResults(s: GameState) {
    if (s.playing) return
    val v = s.view
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                if (s.stage == "match_over") "${s.matchWinners.joinToString { s.names[it] }} won the match!"
                else "${v.winner?.let { s.names[it] } ?: "Nobody"} won the round.",
                fontSize = 28.sp, fontWeight = FontWeight.ExtraBold,
            )
            if (s.stage == "match_over") Text("${s.losers.joinToString { s.names[it] }} reached ${s.losingScore} points. Lowest total wins.", fontSize = 18.sp)
            Row(Modifier.fillMaxWidth()) {
                Text("Player", Modifier.weight(2f), fontWeight = FontWeight.Bold, fontSize = 20.sp)
                Text("Round", Modifier.weight(1f), fontWeight = FontWeight.Bold, fontSize = 20.sp)
                Text("Total", Modifier.weight(1f), fontWeight = FontWeight.Bold, fontSize = 20.sp)
                Text("Wins", Modifier.weight(1f), fontWeight = FontWeight.Bold, fontSize = 20.sp)
            }
            HorizontalDivider()
            s.names.forEachIndexed { seat, name ->
                Row(Modifier.fillMaxWidth()) {
                    Text(name + if (seat == v.winner) " ★" else "", Modifier.weight(2f), fontSize = 22.sp, fontWeight = if (seat == v.winner) FontWeight.Bold else FontWeight.Normal)
                    Text("+${s.roundPoints?.getOrNull(seat) ?: 0}", Modifier.weight(1f), fontSize = 22.sp)
                    Text(s.totals[seat].toString(), Modifier.weight(1f), fontSize = 22.sp, color = if (seat in s.losers) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
                    Text(s.wins[seat].toString(), Modifier.weight(1f), fontSize = 22.sp)
                }
            }
            Text("The host moves on from their own device.", fontSize = 16.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** The last few lines of table talk, read-only. Hidden when chat is off or nobody has said anything. */
@Composable
private fun TableTalk(ui: UiState) {
    val s = ui.game ?: return
    val lines = ui.chat.filter { it.name !in ui.hidden }.takeLast(4)
    if (s.chatOff || lines.isEmpty()) return
    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("Table talk", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurfaceVariant)
            lines.forEach { Text(if (it.system) it.text else "${it.name}: ${it.text}", fontSize = 20.sp) }
        }
    }
}
