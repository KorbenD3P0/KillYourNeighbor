package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.BoardRow
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

@Composable
fun CirclesScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    val v = ui.circleView
    var name by rememberSaveable { mutableStateOf("") }
    var code by rememberSaveable { mutableStateOf("") }
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("CIRCLES", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary,
                fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            if (v.loading) CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
            else TextButton(vm::refreshCircles) { Text("Refresh") }
        }
        Text("Your circles", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        Text("A circle is a group of friends with its own leaderboard. Only games where two or more of you sat at the same table count.",
            style = MaterialTheme.typography.bodyLarge)
        if (v.offline) Text("Can’t reach the server, so this may be out of date.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)

        v.list.forEach { c ->
            Panel(modifier = Modifier.clickable { vm.openCircle(c.id) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(c.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    if (c.owner) Text("owner", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                }
                Text(if (c.members == 1) "1 member" else "${c.members} members", style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (v.list.isEmpty() && !v.loading) Text("You are not in any circle yet.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)

        Panel("Start a circle") {
            OutlinedTextField(name, { name = it.take(24) }, label = { Text("Circle name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button({ vm.createCircle(name.trim()); name = "" }, Modifier.fillMaxWidth(), enabled = name.isNotBlank() && !v.loading) { Text("Make circle") }
        }
        Panel("Join with a code") {
            OutlinedTextField(code, { code = it.take(12) }, label = { Text("Circle code") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button({ vm.joinCircle(code); code = "" }, Modifier.fillMaxWidth(), enabled = code.isNotBlank() && !v.loading) { Text("Join") }
        }
        Text("Members of a circle can see each other’s display names, wins and scores in it, and nothing else.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun CircleScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    val v = ui.circleView
    val c = v.open
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current
    var renaming by rememberSaveable { mutableStateOf(false) }
    var newName by rememberSaveable(c?.name) { mutableStateOf(c?.name ?: "") }
    var confirmLeave by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf<BoardRow?>(null) }

    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("CIRCLE", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary,
                fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            if (v.loading) CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
            else TextButton(vm::refreshOpenCircle) { Text("Refresh") }
        }
        if (c == null) {
            Text("Loading…", style = MaterialTheme.typography.bodyLarge)
            return@Column
        }
        Text(c.name, style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        if (v.offline) Text("Can’t reach the server, so this may be out of date.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)

        Panel("Invite friends") {
            Text("Anyone with this code can join, so share it only with people you want in.", style = MaterialTheme.typography.bodyMedium)
            Text(c.code, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({ clipboard.setText(AnnotatedString(c.code)) }) { Text("Copy") }
                OutlinedButton({ shareText(context, "Join my Kill Your Neighbor circle \"${c.name}\": open the app, go to Profile, Circles, and enter the code ${c.code}", "Invite to ${c.name}") }) { Text("Share") }
            }
        }

        Text("Leaderboard", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        Panel {
            Row(Modifier.fillMaxWidth()) {
                Text("#", Modifier.width(28.dp), style = MaterialTheme.typography.labelMedium)
                Text("Player", Modifier.weight(1f), style = MaterialTheme.typography.labelMedium)
                Text("Won", Modifier.width(48.dp), style = MaterialTheme.typography.labelMedium)
                Text("Games", Modifier.width(56.dp), style = MaterialTheme.typography.labelMedium)
            }
            HorizontalDivider()
            c.board.forEach { r ->
                Row(Modifier.fillMaxWidth().then(if (c.owner && !r.you) Modifier.clickable { removing = r } else Modifier), verticalAlignment = Alignment.CenterVertically) {
                    Text("${r.rank}", Modifier.width(28.dp), fontWeight = FontWeight.Bold)
                    Text(r.name + (if (r.you) " (you)" else "") + (if (r.owner) " ★" else ""), Modifier.weight(1f),
                        fontWeight = if (r.you) FontWeight.Bold else FontWeight.Normal)
                    Text("${r.won}", Modifier.width(48.dp))
                    Text("${r.games}", Modifier.width(56.dp))
                }
            }
            if (c.board.all { it.games == 0 }) {
                Text("No shared games yet. Sit at the same table as a member while you are all signed in, and finish a match.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (c.owner && c.board.size > 1) Text("Tap a member to remove them.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }

        Panel("Circle settings") {
            if (c.owner) {
                if (renaming) {
                    OutlinedTextField(newName, { newName = it.take(24) }, label = { Text("Circle name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button({ vm.renameCircle(newName.trim()); renaming = false }, enabled = newName.isNotBlank()) { Text("Save") }
                        TextButton({ renaming = false; newName = c.name }) { Text("Cancel") }
                    }
                } else OutlinedButton({ renaming = true }, Modifier.fillMaxWidth()) { Text("Rename circle") }
            }
            TextButton({ confirmLeave = true }, Modifier.fillMaxWidth()) { Text("Leave this circle", color = MaterialTheme.colorScheme.error) }
        }
    }

    if (confirmLeave && c != null) {
        AlertDialog(
            onDismissRequest = { confirmLeave = false },
            title = { Text("Leave ${c.name}?") },
            text = { Text(if (c.board.size == 1) "You are the only member, so the circle will be deleted." else "You can rejoin later with the circle’s code." +
                if (c.owner) " Someone else will become the owner." else "") },
            confirmButton = { TextButton({ confirmLeave = false; vm.leaveCircle() }) { Text("Leave", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ confirmLeave = false }) { Text("Stay") } },
        )
    }
    removing?.let { r ->
        AlertDialog(
            onDismissRequest = { removing = null },
            title = { Text("Remove ${r.name}?") },
            text = { Text("They lose their place on this leaderboard. They can rejoin with the code.") },
            confirmButton = { TextButton({ removing = null; vm.removeFromCircle(r.id) }) { Text("Remove", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ removing = null }) { Text("Keep") } },
        )
    }
}
