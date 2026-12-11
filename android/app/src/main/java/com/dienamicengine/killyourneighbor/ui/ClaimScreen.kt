package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

/** Someone opened an invitation link: take an open seat, or replace a CPU mid-game. */
@Composable
fun ClaimScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    var name by rememberSaveable(ui.savedName) { mutableStateOf(ui.savedName) }
    val code = ui.invite?.code ?: ""
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("YOU’RE INVITED", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        Text("Kill Your Neighbor", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        Panel {
            Text("You’ve been given a seat in game $code. If the seat is being played by a CPU, you take over its cards, points and wins " +
                "right where it left off. In a “take your time” game you can play when your turn comes, then close the app and come back later.")
            OutlinedTextField(name, { name = it.take(16) }, label = { Text("Your name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button({ vm.claim(name.trim()) }, Modifier.fillMaxWidth(), enabled = name.isNotBlank() && !ui.busy) {
                Text(if (ui.busy) "Connecting…" else "Take my seat")
            }
            OutlinedButton(vm::cancelClaim, Modifier.fillMaxWidth()) { Text("Not now") }
            Text("Your invitation works once. Afterwards this phone remembers you.", style = MaterialTheme.typography.bodySmall)
        }
    }
}
