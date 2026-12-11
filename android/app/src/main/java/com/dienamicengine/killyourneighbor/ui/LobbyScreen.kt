package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.text.KeyboardOptions
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

@Composable
fun LobbyScreen(ui: UiState, vm: GameViewModel, onOpenChat: () -> Unit, modifier: Modifier = Modifier) {
    val lobby = ui.lobby ?: return
    val ctx = LocalContext.current
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("LOBBY", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        Text("Waiting for players", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.ExtraBold)
        Panel {
            Text("Game code", style = MaterialTheme.typography.labelMedium)
            Text(lobby.code, fontSize = 52.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 8.sp, color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center)
            OutlinedButton({ shareText(ctx, "Join my Kill Your Neighbor game! Open https://dienamic-engine.com/kyn/?code=${lobby.code} or enter the code ${lobby.code} in the app.", "Invite friends") },
                Modifier.fillMaxWidth()) { Text("Share invite") }
        }

        Panel("Players (${lobby.players.size + lobby.cpus} of ${lobby.maxPlayers} seats)") {
            lobby.players.forEach { p ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(p.name, fontWeight = FontWeight.SemiBold)
                    if (lobby.youSeat == p.seat) Tag("you")
                    if (p.host) Tag("host")
                    if (!p.connected) Tag("reconnecting")
                    if (p.muted) Tag("muted")
                    if (lobby.youHost && !p.host) {
                        Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End) {
                            TextButton({ vm.mute(p.seat, !p.muted) }) { Text(if (p.muted) "Unmute" else "Mute") }
                            TextButton({ vm.kick(p.seat) }) { Text("Remove", color = MaterialTheme.colorScheme.error) }
                        }
                    }
                }
            }
            repeat(lobby.cpus) { i -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Text("CPU ${i + 1}", fontWeight = FontWeight.SemiBold); Tag("computer") } }
        }

        if (lobby.youHost) HostSettings(ui, vm) else {
            Text("The host will start the game.", style = MaterialTheme.typography.bodyLarge)
            Text("CPU players: ${lobby.cpus} · Decks: ${lobby.decks} · Starting card effect: ${if (lobby.startEffects) "on" else "off"} · " +
                "Match ends at ${lobby.losingScore} points", style = MaterialTheme.typography.bodySmall)
        }
        val total = lobby.players.size + lobby.cpus
        if (lobby.youHost) {
            Button(vm::start, Modifier.fillMaxWidth(), enabled = total >= lobby.minPlayers) { Text("Start game") }
            if (total < lobby.minPlayers) Text("Need at least ${lobby.minPlayers} players. Add a CPU, or wait for a friend to join with the code.",
                style = MaterialTheme.typography.bodySmall)
        }
        OutlinedButton(onOpenChat, Modifier.fillMaxWidth()) { Text(if (ui.unread > 0) "Table talk (${ui.unread} new)" else "Table talk") }
        OutlinedButton(vm::toTitle, Modifier.fillMaxWidth()) { Text("My games") }
        OutlinedButton(vm::leave, Modifier.fillMaxWidth()) { Text("Leave") }
    }
}

@Composable
fun Tag(text: String) {
    Surface(shape = RoundedCornerShape(50), color = MaterialTheme.colorScheme.surfaceVariant) {
        Text(text, Modifier.padding(horizontal = 10.dp, vertical = 3.dp), style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun HostSettings(ui: UiState, vm: GameViewModel) {
    val l = ui.lobby ?: return
    var losing by remember(l.losingScore) { mutableStateOf(l.losingScore.toString()) }
    Panel("Host settings") {
        Stepper("CPU players", l.cpus, 0..(l.maxPlayers - l.players.size).coerceAtLeast(0), { vm.config(cpus = it) })
        Stepper("Decks", l.decks, 1..8, { vm.config(decks = it) })
        OutlinedTextField(losing, {
            losing = it.filter(Char::isDigit).take(4)
            losing.toIntOrNull()?.takeIf { n -> n in 50..1000 }?.let { n -> vm.config(losingScore = n) }
        }, label = { Text("Losing score (50–1000)") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            keyboardOptions = KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Starting card has its effect", Modifier.weight(1f))
            Switch(l.startEffects, { vm.config(startEffects = it) })
        }
    }
}
