package com.dienamicengine.killyourneighbor.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.dienamicengine.killyourneighbor.Popup
import com.dienamicengine.killyourneighbor.PopupKind

private fun colorFor(kind: PopupKind) = when (kind) {
    PopupKind.OWED -> Color(0xFFC2410C)
    PopupKind.PENALTY -> Color(0xFF9A3412)
    PopupKind.BUSTED -> Color(0xFFB91C1C)
    PopupKind.FREE -> Color(0xFF1D4ED8)
    PopupKind.SKIP -> Color(0xFF0F766E)
    PopupKind.REVERSE -> Color(0xFF6D28D9)
}

/** The smack-talk overlay: drops in near the top of the screen, taps away, and is read out by screen readers. */
@Composable
fun PopupOverlay(popup: Popup?, onDismiss: () -> Unit, modifier: Modifier = Modifier, big: Boolean = false) {
    val k = if (big) 1.7f else 1f      // the table screen is read from across a room
    Box(modifier.fillMaxWidth().padding(top = 72.dp, start = 16.dp, end = 16.dp), contentAlignment = Alignment.TopCenter) {
        AnimatedContent(
            targetState = popup,
            transitionSpec = {
                (fadeIn(tween(250)) + scaleIn(initialScale = 0.8f) + slideInVertically { -it / 3 }) togetherWith fadeOut(tween(250))
            },
            label = "popup",
        ) { p ->
            if (p != null) {
                Surface(
                    color = colorFor(p.kind), contentColor = Color.White, shape = RoundedCornerShape(18.dp), shadowElevation = 12.dp,
                    modifier = Modifier.widthIn(max = (420 * k).dp).clickable(onClick = onDismiss)
                        .semantics { liveRegion = LiveRegionMode.Polite },
                ) {
                    Column(Modifier.padding(horizontal = 20.dp, vertical = 14.dp), horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(p.icon, fontSize = (40 * k).sp)
                        Text(p.title, fontSize = (26 * k).sp, fontWeight = FontWeight.ExtraBold, textAlign = TextAlign.Center)
                        Text(p.text, fontSize = (15 * k).sp, textAlign = TextAlign.Center)
                        Text(p.quip, fontSize = (14 * k).sp, fontStyle = FontStyle.Italic, textAlign = TextAlign.Center,
                            modifier = Modifier.padding(top = 4.dp))
                        if (!big) Text("Tap to dismiss", fontSize = 12.sp, color = Color.White.copy(alpha = 0.75f),
                            modifier = Modifier.padding(top = 8.dp))
                    }
                }
            }
        }
    }
}
