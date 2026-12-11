package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.dienamicengine.killyourneighbor.GameViewModel
import com.dienamicengine.killyourneighbor.UiState

private val QUIPS = listOf("Nice one 👏", "Ouch 😬", "You’re toast 🍞", "Your move!", "GG", "Who, me? 😇")

/** Table talk: messages, quick quips, and (for the host) mute and chat-off controls. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ChatSheet(ui: UiState, vm: GameViewModel, onClose: () -> Unit) {
    val me = ui.game?.seat ?: ui.lobby?.youSeat
    val isHost = ui.game?.host ?: ui.lobby?.youHost ?: false
    val chatOff = ui.game?.chatOff ?: ui.lobby?.chatOff ?: false
    val muted = ui.game?.youMuted ?: ui.lobby?.youMuted ?: false
    val blocked = chatOff || muted
    var text by remember { mutableStateOf("") }
    var settings by remember { mutableStateOf(false) }
    val list = rememberLazyListState()
    val shown = ui.chat.filter { it.system || it.name !in ui.hidden }

    LaunchedEffect(Unit) { vm.chatVisible(true) }
    LaunchedEffect(shown.size) { if (shown.isNotEmpty()) list.animateScrollToItem(shown.size - 1) }

    ModalBottomSheet(onDismissRequest = { vm.chatVisible(false); onClose() }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.imePadding().navigationBarsPadding().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Table talk", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                TextButton({ settings = !settings }) { Text(if (settings) "Back to chat" else "Chat settings") }
            }
            if (settings) {
                ChatSettings(ui, vm, me, isHost, chatOff)
            } else {
                LazyColumn(state = list, modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp, max = 320.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (shown.isEmpty()) item { Text("No messages yet. Trash talk is encouraged (nicely).", color = MaterialTheme.colorScheme.onSurfaceVariant) }
                    items(shown) { m ->
                        if (m.system) Text(m.text, fontStyle = FontStyle.Italic, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        else Text(buildAnnotatedString {
                            withStyle(SpanStyle(fontWeight = FontWeight.Bold, color = if (m.seat != null && m.seat == me) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface)) { append(m.name + ": ") }
                            append(m.text)
                        })
                    }
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    QUIPS.forEach { q -> AssistChip(onClick = { vm.say(q) }, label = { Text(q) }, enabled = !blocked) }
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        text, { text = it.take(200) }, Modifier.weight(1f), enabled = !blocked, singleLine = true,
                        placeholder = { Text(if (chatOff) "The host turned chat off" else if (muted) "The host has muted you" else "Say something…") },
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { vm.say(text); text = "" }),
                    )
                    Button({ vm.say(text); text = "" }, enabled = !blocked && text.isNotBlank()) { Text("Send") }
                }
            }
        }
    }
}

@Composable
private fun ChatSettings(ui: UiState, vm: GameViewModel, me: Int?, isHost: Boolean, chatOff: Boolean) {
    data class Person(val name: String, val seat: Int, val muted: Boolean)
    val people: List<Person> = ui.game?.let { g ->
        g.names.indices.filter { it != me && !g.cpu[it] && it !in g.open }.map { Person(g.names[it], it, it in g.muted) }
    } ?: ui.lobby?.players?.filter { it.seat != me }?.map { Person(it.name, it.seat, it.muted) } ?: emptyList()

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (isHost) Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Chat is on for the table", Modifier.weight(1f))
            Switch(!chatOff, { vm.chatOff(!it) })
        }
        if (people.isEmpty()) Text("Nobody else is at the table yet.")
        people.forEach { p ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(p.name + if (p.muted) " (muted)" else "", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                OutlinedButton({ vm.toggleHidden(p.name) }) { Text(if (p.name in ui.hidden) "Show" else "Hide for me") }
                if (isHost) OutlinedButton({ vm.mute(p.seat, !p.muted) }) { Text(if (p.muted) "Unmute" else "Mute all") }
            }
        }
        Text("“Hide for me” only affects this phone. Muting is the host’s call and silences someone for everybody.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
