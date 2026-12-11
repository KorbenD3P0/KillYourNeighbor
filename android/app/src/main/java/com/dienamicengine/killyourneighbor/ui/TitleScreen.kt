package com.dienamicengine.killyourneighbor.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameRow
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState
import com.dienamicengine.killyourneighbor.byUrgency
import com.dienamicengine.killyourneighbor.scoreText
import com.dienamicengine.killyourneighbor.statusText

/** Where the app opens: start a game, or go back to one that is already under way. */
@Composable
fun TitleScreen(ui: UiState, vm: GameViewModel, modifier: Modifier = Modifier) {
    var forgetting by remember { mutableStateOf<GameRow?>(null) }
    // Android 13+ asks the person before the app may show notifications; older versions go straight through
    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) vm.enablePush() else vm.refreshPush()
    }
    Column(modifier.verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("MULTIPLAYER", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        Text("Kill Your Neighbor", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.ExtraBold)
        Text("Shed your cards before your neighbors shed theirs.", style = MaterialTheme.typography.bodyLarge)
        Button(vm::showHome, Modifier.fillMaxWidth()) { Text("New game or join with a code") }
        OutlinedButton(vm::showProfile, Modifier.fillMaxWidth()) {
            Text(if (ui.profile != null) "Profile: ${ui.profile.name}" else "Profile and game history")
        }
        OutlinedButton(vm::showTransfer, Modifier.fillMaxWidth()) { Text("Move from another device") }
        if (ui.push.available && ui.games.any { it.summary?.slow == true }) {
            if (!ui.push.on) {
                Panel("Your turn, on your phone") {
                    Text("Get a nudge when it becomes your turn in a take-your-time game. It only names the game, never your cards.", style = MaterialTheme.typography.bodyMedium)
                    Button({
                        if (ui.push.needsPermission && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) askPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
                        else vm.enablePush()
                    }, Modifier.fillMaxWidth()) { Text("Turn on notifications") }
                }
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Turn notifications are on.", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TextButton(vm::disablePush) { Text("Turn off") }
                }
            }
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Your games", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            if (ui.gamesLoading) CircularProgressIndicator(Modifier.size(20.dp).padding(end = 0.dp), strokeWidth = 2.dp)
            else IconButton(vm::refreshGames) { Icon(Icons.Filled.Refresh, contentDescription = "Refresh your games") }
        }
        if (ui.gamesOffline) {
            Text("Can’t reach the server, so these may be out of date.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        }
        if (ui.games.isEmpty()) {
            Text("Games you start or join show up here, so you can play several at once and come back to each one.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        ui.games.byUrgency().forEach { row -> GameCard(row, onOpen = { vm.resume(row.saved.code) }, onForget = { forgetting = row }) }
    }
    forgetting?.let { row ->
        AlertDialog(
            onDismissRequest = { forgetting = null },
            title = { Text("Remove ${row.saved.code} from your list?") },
            text = { Text("This only clears it from this phone. Your seat stays taken, and you can come back with your personal link if you saved it.") },
            confirmButton = { TextButton({ vm.forget(row.saved.code); forgetting = null }) { Text("Remove", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton({ forgetting = null }) { Text("Keep") } },
        )
    }
}

@Composable
private fun GameCard(row: GameRow, onOpen: () -> Unit, onForget: () -> Unit) {
    val s = row.summary
    var menu by remember { mutableStateOf(false) }
    Panel(modifier = Modifier.clickable(onClick = onOpen)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(row.saved.code, fontWeight = FontWeight.ExtraBold, style = MaterialTheme.typography.titleLarge)
                    if (s?.slow == true) Tag("Take your time")
                }
                Text(s.statusText(), fontWeight = FontWeight.SemiBold,
                    color = if (s?.yourTurn == true) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface)
                if (s != null) {
                    Text(s.scoreText(), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(s.names.joinToString(", "), style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Column {
                IconButton({ menu = true }) { Icon(Icons.Filled.MoreVert, contentDescription = "Options for game ${row.saved.code}") }
                DropdownMenu(menu, { menu = false }) {
                    DropdownMenuItem(text = { Text("Remove from my list") }, onClick = { menu = false; onForget() })
                }
            }
        }
    }
}
