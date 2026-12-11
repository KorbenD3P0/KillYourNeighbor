package com.dienamicengine.killyourneighbor.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Green = Color(0xFF3FDC9A)
val InkDark = Color(0xFF0F1115)

private val Dark = darkColorScheme(
    primary = Green, onPrimary = InkDark, secondary = Color(0xFFB7C4FF), background = InkDark, surface = Color(0xFF171A21),
    surfaceVariant = Color(0xFF232733), onSurface = Color(0xFFE6E8EE), onSurfaceVariant = Color(0xFFB4B9C6),
    error = Color(0xFFFF8A80), outline = Color(0xFF4A5060),
)
private val Light = lightColorScheme(
    primary = Color(0xFF00694A), onPrimary = Color.White, secondary = Color(0xFF3F51B5), background = Color(0xFFF7F8FA),
    surface = Color.White, surfaceVariant = Color(0xFFE9ECF2), onSurface = Color(0xFF14171C), onSurfaceVariant = Color(0xFF454B58),
    error = Color(0xFFB3261E), outline = Color(0xFF8A90A0),
)

@Composable
fun KynTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, content = content)
}
