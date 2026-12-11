package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.dienamicengine.killyourneighbor.Card

private val RedInk = Color(0xFFB3261E)
private val JokerInk = Color(0xFF6B2FB3)

/** A face-up card. [legal] cards glow and can be tapped. */
@Composable
fun PlayingCard(card: Card, width: Dp = 58.dp, legal: Boolean = false, onClick: (() -> Unit)? = null, modifier: Modifier = Modifier) {
    val ink = when { card.isJoker -> JokerInk; card.isRed -> RedInk; else -> Color(0xFF111111) }
    val border = if (legal) BorderStroke(3.dp, Green) else BorderStroke(2.dp, Color(0xFFC9CCD6))
    val base = modifier.width(width).aspectRatio(1f / 1.4f).semantics { contentDescription = card.label }
    val content: @Composable () -> Unit = {
        Column(Modifier.fillMaxSizeCentered(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Text(if (card.isJoker) "Joker" else card.face, color = ink, fontWeight = FontWeight.Bold,
                fontSize = (width.value * if (card.isJoker) 0.2f else 0.36f).sp, maxLines = 1)
            Text(card.suitSymbol, color = ink, fontSize = (width.value * 0.5f).sp)
        }
    }
    if (onClick != null) {
        Surface(onClick = onClick, modifier = base, shape = RoundedCornerShape(9.dp), color = Color.White, border = border,
            shadowElevation = if (legal) 6.dp else 1.dp, content = content)
    } else {
        Surface(modifier = base, shape = RoundedCornerShape(9.dp), color = Color.White, border = border, shadowElevation = 1.dp, content = content)
    }
}

private fun Modifier.fillMaxSizeCentered() = this.then(Modifier.fillMaxSize())

/** The back of a card (draw pile). */
@Composable
fun CardBack(width: Dp = 58.dp, modifier: Modifier = Modifier) {
    Surface(
        modifier = modifier.width(width).aspectRatio(1f / 1.4f), shape = RoundedCornerShape(9.dp),
        border = BorderStroke(2.dp, Color.White), color = Color(0xFF24508F),
    ) {
        Column(Modifier.background(Brush.linearGradient(listOf(Color(0xFF24508F), Color(0xFF1B3D70), Color(0xFF24508F)))).fillMaxSize()) {}
    }
}

/** A row of tiny card backs: how many cards a seat holds. */
@Composable
fun MiniHand(count: Int) {
    Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        repeat(minOf(count, 14)) {
            Column(Modifier.size(width = 9.dp, height = 13.dp).clip(RoundedCornerShape(2.dp)).background(Color(0xFF24508F))) {}
        }
        if (count > 14) Text("+${count - 14}", fontSize = 11.sp)
    }
}
