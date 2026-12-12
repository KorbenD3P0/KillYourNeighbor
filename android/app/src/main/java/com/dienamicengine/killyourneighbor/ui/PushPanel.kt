package com.dienamicengine.killyourneighbor.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

/** The switch for "it's your turn" notifications, on the title screen and inside take-your-time games. Hidden when this build can't send them. */
@Composable
fun PushPanel(ui: UiState, vm: GameViewModel) {
    // Android 13+ asks the person before the app may show notifications; older versions go straight through
    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) vm.enablePush() else vm.refreshPush()
    }
    if (!ui.push.available) return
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
