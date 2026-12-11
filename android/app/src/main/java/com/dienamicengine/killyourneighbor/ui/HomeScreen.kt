package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

private val TURN_LIMITS = listOf(0 to "No limit", 12 to "12 h", 24 to "24 h", 72 to "3 days")

@Composable
fun HomeScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    var joinCode by rememberSaveable(ui.prefillCode) { mutableStateOf(ui.prefillCode) }
    var joinName by rememberSaveable(ui.savedName) { mutableStateOf(ui.savedName) }
    var pasted by rememberSaveable { mutableStateOf("") }
    var watchCode by rememberSaveable { mutableStateOf("") }
    val clipboard = LocalClipboardManager.current
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("MULTIPLAYER", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        Text("Kill Your Neighbor", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        Text("Shed your cards before your neighbors shed theirs. One person hosts, everyone else joins with the game code. " +
            "Each player only ever sees their own hand.", style = MaterialTheme.typography.bodyLarge)

        Panel("Keep playing a game from the website") {
            Text("On the game page, open \u201cContinue on another device or in the app\u201d and copy your personal link. " +
                "Paste it here to sit back down in your seat, with your cards and score.", style = MaterialTheme.typography.bodyMedium)
            OutlinedTextField(pasted, { pasted = it }, label = { Text("Personal link") }, minLines = 2, maxLines = 4, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedButton({ clipboard.getText()?.text?.let { pasted = it } }, Modifier.weight(1f)) { Text("Paste") }
                Button({ vm.openPastedLink(pasted) }, Modifier.weight(1f), enabled = pasted.isNotBlank() && !ui.busy) { Text("Continue") }
            }
        }

        Panel("Join a game") {
            OutlinedTextField(joinCode, { joinCode = it.uppercase().take(24) }, label = { Text("Game code") }, singleLine = true,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters), modifier = Modifier.fillMaxWidth(),
                supportingText = { Text("Ask the host for the code on their screen, or open the link they sent you.") })
            OutlinedTextField(joinName, { joinName = it.take(16) }, label = { Text("Your name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button({ vm.join(joinCode, joinName.trim()) }, Modifier.fillMaxWidth(),
                enabled = joinCode.isNotBlank() && joinName.isNotBlank() && !ui.busy) { Text(if (ui.busy) "Connecting…" else "Join") }
        }
        Panel("Show a game on this screen") {
            Text("Put the table on a tablet, or on a phone cast to a TV, so everyone in the room can see the scores, the top card and whose turn it is. " +
                "It shows no one\u2019s hand and has no controls.", style = MaterialTheme.typography.bodyMedium)
            OutlinedTextField(watchCode, { watchCode = it.uppercase().take(24) }, label = { Text("Game code") }, singleLine = true,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters), modifier = Modifier.fillMaxWidth())
            OutlinedButton({ vm.watch(watchCode) }, Modifier.fillMaxWidth(), enabled = watchCode.isNotBlank() && !ui.busy) { Text("Show on this screen") }
        }
        HostPanel(ui, vm)
        Text("Your display name is shown to the other players in your game and is not saved on the server. " +
            "This app remembers your seat so you can come back after closing it.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun HostPanel(ui: UiState, vm: GameViewModel) {
    var name by rememberSaveable(ui.savedName) { mutableStateOf(ui.savedName) }
    var slow by rememberSaveable { mutableStateOf(false) }
    var cpus by rememberSaveable { mutableIntStateOf(1) }
    var seats by rememberSaveable { mutableIntStateOf(3) }
    var limit by rememberSaveable { mutableIntStateOf(0) }
    var decks by rememberSaveable { mutableIntStateOf(1) }
    var losing by rememberSaveable { mutableStateOf("300") }
    var effects by rememberSaveable { mutableStateOf(true) }
    var custom by rememberSaveable { mutableStateOf("") }
    var error by rememberSaveable { mutableStateOf<String?>(null) }

    Panel("Host a game") {
        OutlinedTextField(name, { name = it.take(16) }, label = { Text("Your name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        Text("How will you play?", fontWeight = FontWeight.SemiBold)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(!slow, { slow = false }, label = { Text("Live: all online together") })
            FilterChip(slow, { slow = true; if (cpus == 0 && seats == 1) seats = 3 }, label = { Text("Take your time") })
        }
        if (slow) {
            Text("Play a turn, leave, come back later. The game starts at once and everyone you invite gets a link to take a seat whenever they can.",
                style = MaterialTheme.typography.bodySmall)
            Stepper("People (including you)", seats, 1..6, { seats = it })
            Text("Turn limit (a CPU plays a turn that takes longer)", style = MaterialTheme.typography.bodyMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                TURN_LIMITS.forEach { (h, label) -> FilterChip(limit == h, { limit = h }, label = { Text(label, maxLines = 1, overflow = TextOverflow.Clip) }) }
            }
        }
        Stepper("CPU players", cpus, 0..5, { cpus = it })
        Stepper("Decks", decks, 1..8, { decks = it })
        OutlinedTextField(losing, { losing = it.filter(Char::isDigit).take(4) }, label = { Text("Losing score (50–1000)") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number), modifier = Modifier.fillMaxWidth(),
            supportingText = { Text("The match ends when someone reaches this many points. Lowest total wins.") })
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Starting card has its effect", Modifier.weight(1f))
            Switch(effects, { effects = it })
        }
        OutlinedTextField(custom, { custom = it.uppercase().take(20) }, label = { Text("Your own code (optional, 6–20 letters or numbers)") },
            modifier = Modifier.fillMaxWidth())
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Button({
            val score = losing.toIntOrNull()
            val total = (if (slow) seats else 1) + cpus
            error = when {
                name.isBlank() -> "Enter your name."
                score == null || score !in 50..1000 -> "The losing score must be from 50 to 1000."
                total > 6 -> "A table seats at most 6 players, people and CPUs together."
                slow && total < 2 -> "Add at least one more person or a CPU. It takes two to play."
                else -> null
            }
            if (error == null) vm.host(GameViewModel.HostOptions(name.trim(), cpus, effects, score!!, decks, slow, seats, limit, custom.ifBlank { null }))
        }, Modifier.fillMaxWidth(), enabled = !ui.busy) { Text("Create game") }
    }
}
