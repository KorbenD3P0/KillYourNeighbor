package com.dienamicengine.killyourneighbor

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dienamicengine.killyourneighbor.ui.ChatSheet
import com.dienamicengine.killyourneighbor.ui.ClaimScreen
import com.dienamicengine.killyourneighbor.ui.TableGameScreen
import com.dienamicengine.killyourneighbor.ui.TableLobbyScreen
import com.dienamicengine.killyourneighbor.ui.GameScreen
import com.dienamicengine.killyourneighbor.ui.HomeScreen
import com.dienamicengine.killyourneighbor.ui.KynTheme
import com.dienamicengine.killyourneighbor.ui.LobbyScreen
import com.dienamicengine.killyourneighbor.ui.PopupOverlay
import com.dienamicengine.killyourneighbor.ui.CircleScreen
import com.dienamicengine.killyourneighbor.ui.CirclesScreen
import com.dienamicengine.killyourneighbor.ui.ProfileScreen
import com.dienamicengine.killyourneighbor.ui.TransferScreen
import com.dienamicengine.killyourneighbor.ui.TitleScreen

class MainActivity : ComponentActivity() {
    private val vm: GameViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Push.createChannel(this)
        if (savedInstanceState == null) handleLink(intent)
        setContent { KynTheme { App(vm) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleLink(intent)
    }

    private fun handleLink(i: Intent?) {
        // tapping a "your turn" notification: Android hands the message's data to the launcher intent as extras
        if (i?.getStringExtra("type") == "turn") i.getStringExtra("code")?.let { vm.resume(it) }
        val d = i?.data ?: return
        val transfer = parseTransferCode(d.getQueryParameter("transfer"))
        if (transfer != null && d.getQueryParameter("code") == null) { vm.openTransferLink(transfer); return }
        vm.openLink(d.getQueryParameter("code"), d.getQueryParameter("key"), d.getQueryParameter("back"))
    }
}

@Composable
private fun App(vm: GameViewModel) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val snack = remember { SnackbarHostState() }
    var chatOpen by remember { mutableStateOf(false) }

    LaunchedEffect(ui.notice?.id) { ui.notice?.let { snack.showSnackbar(it.text); vm.clearNotice() } }
    if (ui.screen != Screen.LOBBY && ui.screen != Screen.GAME) chatOpen = false
    // back always goes one step toward the title screen; from a game it keeps the seat and leaves the game running
    BackHandler(enabled = ui.screen == Screen.CLAIM) { vm.cancelClaim() }
    BackHandler(enabled = ui.screen == Screen.HOME || ui.screen == Screen.PROFILE || ui.screen == Screen.TRANSFER) { vm.showTitle() }
    BackHandler(enabled = ui.screen == Screen.CIRCLES) { vm.backToProfile() }
    BackHandler(enabled = ui.screen == Screen.CIRCLE) { vm.backToCircles() }
    BackHandler(enabled = (ui.screen == Screen.LOBBY || ui.screen == Screen.GAME) && !chatOpen) { vm.toTitle() }
    // coming back to the app: the list may have changed while we were away
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { vm.refreshPush(); if (ui.screen == Screen.TITLE) vm.refreshGames() }

    Scaffold(snackbarHost = { SnackbarHost(snack) }, containerColor = MaterialTheme.colorScheme.background) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            Column(Modifier.fillMaxSize()) {
                if (ui.reconnecting) {
                    Surface(color = MaterialTheme.colorScheme.errorContainer, modifier = Modifier.fillMaxWidth()) {
                        Text("Connection lost. Reconnecting…", Modifier.padding(8.dp), color = MaterialTheme.colorScheme.onErrorContainer)
                    }
                }
                val m = Modifier.weight(1f)
                when (ui.screen) {
                    Screen.LOADING -> Box(m.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                    Screen.TITLE -> TitleScreen(ui, vm, m)
                    Screen.HOME -> HomeScreen(ui, vm, m)
                    Screen.PROFILE -> ProfileScreen(ui, vm, m)
                    Screen.TRANSFER -> TransferScreen(ui, vm, m)
                    Screen.CIRCLES -> CirclesScreen(ui, vm, m)
                    Screen.CIRCLE -> CircleScreen(ui, vm, m)
                    Screen.CLAIM -> ClaimScreen(ui, vm, m)
                    Screen.LOBBY -> if (ui.watching) TableLobbyScreen(ui, vm, m) else LobbyScreen(ui, vm, { chatOpen = true }, m)
                    Screen.GAME -> if (ui.watching) TableGameScreen(ui, vm, m) else GameScreen(ui, vm, { chatOpen = true }, m)
                }
            }
            if (ui.screen == Screen.GAME) PopupOverlay(ui.popup, vm::dismissPopup, big = ui.watching)
            if (chatOpen) ChatSheet(ui, vm) { chatOpen = false }
        }
    }
}
