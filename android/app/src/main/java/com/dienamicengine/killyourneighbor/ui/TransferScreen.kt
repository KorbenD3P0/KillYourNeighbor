package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

@Composable
fun TransferScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    var code by rememberSaveable { mutableStateOf("") }
    val t = ui.transfer
    val (hasProfile, games) = vm.transferContents()
    val clipboard = LocalClipboardManager.current
    // a code from a scanned link: put it in the box, but leave pressing Move here to the person
    LaunchedEffect(t.incoming) { t.incoming?.let { code = it } }
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("TRANSFER", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        Text("Move from another device", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        Text("Bring your profile and the games you are in from the website (or another phone) with a one-time code.", style = MaterialTheme.typography.bodyLarge)

        Panel("Step by step") {
            Text("Moving always has two sides: the old device makes a code and the new device types it in. Keep both in front of you and finish within ${t.minutes} minutes.",
                style = MaterialTheme.typography.bodyMedium)
            Text("To this phone from a browser or another phone", fontWeight = FontWeight.Bold)
            Text("1. On the old device, open Kill Your Neighbor and go to My games, then “Move to another device”, then “Make a transfer code”.\n" +
                "2. Type that code in the box under “Receive here” below (or scan the square with this phone’s camera and tap the link).\n" +
                "3. Press “Move here”. Your profile and games appear under My games.", style = MaterialTheme.typography.bodyMedium)
            Text("From this phone to an iPhone, iPad or another browser", fontWeight = FontWeight.Bold)
            Text("1. Under “Send from this phone” below, press “Make a transfer code”.\n" +
                "2. On the other device, open play.dienamic-engine.com, choose “Move to another device” and type the code into “Receive here”. On an iPhone, do this inside the Home Screen icon if you added one, because it keeps its own separate saved games.\n" +
                "3. Press “Move here” there. This phone keeps working too.", style = MaterialTheme.typography.bodyMedium)
        }

        Panel("Receive here") {
            Text("On the other device, open Kill Your Neighbor, choose “Move to another device”, then “Make a transfer code”, and type it here. Or paste a personal link copied from a game (“Copy my personal link”).",
                style = MaterialTheme.typography.bodyMedium)
            if (t.incoming != null) {
                Text(if (ui.profile != null) "Press Move here to bring your games over. This replaces the profile on this phone (${ui.profile.name})."
                     else "Press Move here to bring your profile and games to this phone.", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
            }
            OutlinedTextField(code, { code = it.take(600) }, label = { Text("Transfer code or personal link") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button({ vm.receive(code); code = "" }, Modifier.fillMaxWidth(), enabled = code.isNotBlank() && !t.loading) {
                Text(if (t.loading) "Working…" else "Move here")
            }
        }

        Panel("Send from this phone") {
            val what = listOfNotNull(if (hasProfile) "your profile" else null, if (games > 0) (if (games == 1) "1 game" else "$games games") else null)
            Text(if (what.isEmpty()) "There is nothing here to carry yet." else "This will carry ${what.joinToString(" and ")}.", style = MaterialTheme.typography.bodyMedium)
            if (t.code == null) {
                OutlinedButton(vm::makeTransferCode, Modifier.fillMaxWidth(), enabled = what.isNotEmpty() && !t.loading) { Text("Make a transfer code") }
            } else {
                val shown = t.code.take(4) + "-" + t.code.drop(4)
                SelectionContainer { Text(shown, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold) }
                Text("Works once, and for ${t.minutes} minutes. It carries your logins, so don’t share it with anyone else.", style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton({ clipboard.setText(AnnotatedString(shown)) }) { Text("Copy") }
                    OutlinedButton(vm::makeTransferCode, enabled = !t.loading) { Text("New code") }
                }
            }
        }
        Text("After a move, the other device keeps working too. If you open the same game in both places, the one you used last holds the seat.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
