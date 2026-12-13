package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.HistoryGame
import com.dienamicengine.killyourneighbor.Achievement
import com.dienamicengine.killyourneighbor.ProfileStats
import com.dienamicengine.killyourneighbor.SavedProfile
import com.dienamicengine.killyourneighbor.UiState
import java.text.DateFormat
import java.util.Date

@Composable
fun ProfileScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("PROFILE", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        val p = ui.profile
        if (p == null) SignedOut(ui, vm) else SignedIn(p, ui, vm)
    }
}

@Composable
private fun SignedOut(ui: UiState, vm: GameViewModel) {
    var name by rememberSaveable(ui.savedName) { mutableStateOf(ui.savedName) }
    var code by rememberSaveable { mutableStateOf("") }
    val busy = ui.profileView.loading
    Text("Your profile", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
    Text("A profile keeps your wins and your game history, on this phone and any other you sign in on. It is optional: you can always play as a guest.",
        style = MaterialTheme.typography.bodyLarge)
    Panel("Create a profile") {
        OutlinedTextField(name, { name = it.take(16) }, label = { Text("Display name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        Button({ vm.createProfile(name.trim()) }, Modifier.fillMaxWidth(), enabled = name.isNotBlank() && !busy) { Text(if (busy) "Working…" else "Create profile") }
        Text("What we store: your display name, and the results of games you play while signed in (scores and who you played). " +
            "No email or password. You can delete all of it from this screen at any time.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Panel("Already have a profile?") {
        Text("Paste the recovery code from your other device.", style = MaterialTheme.typography.bodyMedium)
        OutlinedTextField(code, { code = it }, label = { Text("Recovery code") }, minLines = 2, maxLines = 3, modifier = Modifier.fillMaxWidth())
        Button({ vm.signIn(code) }, Modifier.fillMaxWidth(), enabled = code.isNotBlank() && !busy) { Text("Sign in") }
    }
}

@Composable
private fun SignedIn(p: SavedProfile, ui: UiState, vm: GameViewModel) {
    val v = ui.profileView
    var renaming by rememberSaveable { mutableStateOf(false) }
    var newName by rememberSaveable(p.name) { mutableStateOf(p.name) }
    var confirmDelete by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current

    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(p.name, style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
            Text("Profile ${p.id}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (v.loading) CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
        else TextButton(vm::refreshProfile) { Text("Refresh") }
    }
    if (v.offline) Text("Can’t reach the server, so this may be out of date.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)

    Stats(v.stats)

    Achievements(v.achievements)

    Button(vm::showCircles, Modifier.fillMaxWidth()) { Text("Circles and leaderboards") }

    Text("Recent games", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
    if (v.history.isEmpty()) {
        Text("Finished games show up here. Play a match to the end while signed in and it is counted.", style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    v.history.forEach { HistoryRow(it) }

    Panel("Recovery code") {
        Text("This is the only way back into your profile on a new phone. Anyone who has it can sign in as you, so keep it private.",
            style = MaterialTheme.typography.bodyMedium)
        if (v.showRecovery) {
            SelectionContainer { Text(p.recoveryCode, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold) }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({ clipboard.setText(AnnotatedString(p.recoveryCode)) }) { Text("Copy") }
                OutlinedButton({ shareText(context, p.recoveryCode, "Save your recovery code") }) { Text("Send to myself") }
                TextButton(vm::toggleRecovery) { Text("Hide") }
            }
        } else {
            OutlinedButton(vm::toggleRecovery) { Text("Show my recovery code") }
        }
    }

    Panel("Name and account") {
        if (renaming) {
            OutlinedTextField(newName, { newName = it.take(16) }, label = { Text("Display name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button({ vm.renameProfile(newName.trim()); renaming = false }, enabled = newName.isNotBlank()) { Text("Save") }
                TextButton({ renaming = false; newName = p.name }) { Text("Cancel") }
            }
        } else {
            OutlinedButton({ renaming = true }, Modifier.fillMaxWidth()) { Text("Change my name") }
        }
        OutlinedButton(vm::signOut, Modifier.fillMaxWidth()) { Text("Sign out on this phone") }
        TextButton({ confirmDelete = true }, Modifier.fillMaxWidth()) { Text("Delete my profile and history", color = MaterialTheme.colorScheme.error) }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Delete your profile?") },
            text = { Text("This permanently removes your profile, your stats and your name from every recorded game. It can’t be undone, and the recovery code stops working.") },
            confirmButton = { TextButton({ confirmDelete = false; vm.deleteProfile() }) { Text("Delete everything", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ confirmDelete = false }) { Text("Keep it") } },
        )
    }
}

@Composable
private fun Achievements(list: List<Achievement>) {
    if (list.isEmpty()) return
    Text("Achievements · ${list.count { it.done }} of ${list.size}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
    Panel {
        list.forEach { a ->
            Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {
                contentDescription = "${a.name}. ${a.text} " + if (a.done) "Earned." else "${a.progress} of ${a.goal}."
            }, horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(if (a.done) "★" else "☆", style = MaterialTheme.typography.titleLarge,
                    color = if (a.done) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline)
                Column(Modifier.weight(1f)) {
                    Text(a.name, fontWeight = FontWeight.SemiBold, color = if (a.done) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(a.text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (!a.done && a.goal > 1) Text("${a.progress}/${a.goal}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun Stats(s: ProfileStats?) {
    val cells = listOf(
        "Games" to (s?.games?.toString() ?: "–"),
        "Won" to (s?.won?.toString() ?: "–"),
        "Lost" to (s?.lost?.toString() ?: "–"),
        "Rounds played" to (s?.roundsPlayed?.toString() ?: "–"),
        "Rounds won" to (s?.roundsWon?.toString() ?: "–"),
        "Best winning score" to (s?.bestWinningScore?.toString() ?: "–"),
    )
    Panel {
        cells.chunked(3).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { (label, value) ->
                    Column(Modifier.weight(1f)) {
                        Text(value, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.ExtraBold)
                        Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

@Composable
private fun HistoryRow(g: HistoryGame) {
    val date = DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date((g.endedSeconds * 1000).toLong()))
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(if (g.won) "Won" else "Lost", fontWeight = FontWeight.ExtraBold, style = MaterialTheme.typography.titleMedium,
                color = if (g.won) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f))
            Text(date, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text("You ${g.total} pts · ${if (g.roundWins == 1) "1 round win" else "${g.roundWins} round wins"} · ${if (g.rounds == 1) "1 round" else "${g.rounds} rounds"}",
            style = MaterialTheme.typography.bodyMedium)
        Text("vs " + g.others.joinToString(", ") { "${it.name} ${it.total}" + if (it.won) " ★" else "" },
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
