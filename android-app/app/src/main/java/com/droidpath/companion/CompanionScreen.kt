package com.droidpath.companion

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// Palette from the DroidPath landing page (docs/index.html): dark graphite
// background, quiet surfaces, hairline borders, lime accent. No gradients.
private val Bg = Color(0xFF0B0D0F)
private val Surface = Color(0xFF12161A)
private val Line = Color(0x17F4F7FA)
private val TextColor = Color(0xFFF2F5F7)
private val Muted = Color(0xFFA3ADB6)
private val Faint = Color(0xFF8F98A6)
private val Accent = Color(0xFFB6F36A)
private val AccentInk = Color(0xFF101408)
private val Danger = Color(0xFFFF9A8A)

@Composable
fun CompanionScreen(
    onSelfCheck: () -> SelfCheckResult,
    daemonStatus: () -> String = { "not running" },
    onDaemonPing: () -> Boolean? = { null },
    daemonPingResult: Boolean? = null,
    daemonNodeCount: Int? = null,
    onStartDaemon: () -> Unit = {},
    onStopDaemon: () -> Unit = {},
    shizukuStatus: () -> String = { "not running" },
) {
    var checked by remember { mutableStateOf(false) }
    var failureNote by remember { mutableStateOf<String?>(null) }
    var daemonText by remember { mutableStateOf(daemonStatus()) }
    // The ping runs off the main thread; the activity feeds the result here
    // via state, so read it directly instead of snapshotting it once.
    var daemonPinged by remember { mutableStateOf<Boolean?>(onDaemonPing()) }
    daemonPinged = daemonPingResult ?: daemonPinged

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Bg)
            .systemBarsPadding()
            .padding(24.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PathGlyph(modifier = Modifier.size(20.dp))
            Spacer(modifier = Modifier.size(10.dp))
            Label(
                text = "DroidPath",
                color = TextColor,
                fontSize = 17.sp,
                fontWeight = FontWeight.Medium,
            )
            Spacer(modifier = Modifier.size(6.dp))
            Label(
                text = "Companion",
                color = Muted,
                fontSize = 17.sp,
                fontWeight = FontWeight.Medium,
            )
        }

        Spacer(modifier = Modifier.height(28.dp))
        StatusCard(
            checked = checked,
            daemonText = daemonText,
            daemonPinged = daemonPinged,
            shizukuStatusText = shizukuStatus(),
            daemonNodeCount = daemonNodeCount,
        )

        failureNote?.let { note ->
            Spacer(modifier = Modifier.height(12.dp))
            Label(
                text = note,
                color = Danger,
                fontFamily = FontFamily.Monospace,
                fontSize = 12.sp,
            )
        }

        Spacer(modifier = Modifier.height(24.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            AccentButton(
                label = "Start daemon",
                onClick = onStartDaemon,
            )
            QuietButton(
                label = "Stop",
                onClick = onStopDaemon,
            )
        }

        Spacer(modifier = Modifier.height(16.dp))
        AccentButton(
            label = "Run self-check",
            onClick = {
                val result = onSelfCheck()
                checked = result.passed
                failureNote = result.missing
                    .takeIf { it.isNotEmpty() }
                    ?.joinToString(separator = ", ", prefix = "Missing assets: ")
            },
        )
    }
}

@Composable
private fun StatusCard(
    checked: Boolean,
    daemonText: String,
    daemonPinged: Boolean?,
    shizukuStatusText: String,
    daemonNodeCount: Int? = null,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(Surface)
            .border(width = 1.dp, color = Line, shape = RoundedCornerShape(14.dp)),
    ) {
        val daemonColor = when {
            daemonPinged == true -> Accent
            daemonPinged == false -> Danger
            else -> Faint
        }
        val daemonValue = when {
            daemonPinged == true -> daemonNodeCount?.let { "pong received · $it nodes" } ?: "pong received"
            daemonPinged == false -> "unreachable"
            else -> daemonText
        }
        StatusRow(label = "Daemon", value = daemonValue, valueColor = daemonColor)
        Hairline()
        StatusRow(label = "Shizuku", value = shizukuStatusText, valueColor = Faint)
        Hairline()
        StatusRow(
            label = "Protocol",
            value = if (checked) "checked" else "ready",
            valueColor = if (checked) Accent else TextColor,
        )
    }
}

@Composable
private fun QuietButton(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .border(width = 1.dp, color = Line, shape = RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 10.dp),
    ) {
        Label(text = label, color = Muted, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun StatusRow(label: String, value: String, valueColor: Color) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
    ) {
        Label(
            text = buildAnnotatedString {
                withStyle(SpanStyle(color = Muted)) { append(label) }
                append(": ")
                withStyle(SpanStyle(color = valueColor)) { append(value) }
            },
            fontFamily = FontFamily.Monospace,
            fontSize = 13.sp,
        )
    }
}

@Composable
private fun Hairline() {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp)
            .height(1.dp)
            .background(Line),
    )
}

@Composable
private fun AccentButton(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(Accent)
            .clickable(onClick = onClick),
    ) {
        Label(
            text = label,
            color = AccentInk,
            fontSize = 15.sp,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.padding(horizontal = 18.dp, vertical = 12.dp),
        )
    }
}

/** Plain text composable on top of BasicText (no Material dependency). */
@Composable
private fun Label(
    text: String,
    modifier: Modifier = Modifier,
    color: Color = TextColor,
    fontFamily: FontFamily? = null,
    fontSize: TextUnit = TextUnit.Unspecified,
    fontWeight: FontWeight? = null,
) {
    Label(
        text = AnnotatedString(text),
        modifier = modifier,
        color = color,
        fontFamily = fontFamily,
        fontSize = fontSize,
        fontWeight = fontWeight,
    )
}

@Composable
private fun Label(
    text: AnnotatedString,
    modifier: Modifier = Modifier,
    color: Color = TextColor,
    fontFamily: FontFamily? = null,
    fontSize: TextUnit = TextUnit.Unspecified,
    fontWeight: FontWeight? = null,
) {
    BasicText(
        text = text,
        modifier = modifier,
        style = TextStyle(
            color = color,
            fontFamily = fontFamily,
            fontSize = fontSize,
            fontWeight = fontWeight,
        ),
    )
}

/** Route glyph from the landing page: a stepped path with node dots, drawn in the accent color. */
@Composable
private fun PathGlyph(modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val scale = size.minDimension / 32f
        val stroke = Path().apply {
            moveTo(9f * scale, 22f * scale)
            lineTo(9f * scale, 12f * scale)
            lineTo(16f * scale, 17f * scale)
            lineTo(23f * scale, 12f * scale)
            lineTo(23f * scale, 22f * scale)
        }
        drawPath(
            path = stroke,
            color = Accent,
            style = Stroke(
                width = 2f * scale,
                cap = StrokeCap.Round,
                join = StrokeJoin.Round,
            ),
        )
        drawCircle(color = Accent, radius = 2.2f * scale, center = Offset(9f * scale, 22f * scale))
        drawCircle(color = Accent, radius = 2.2f * scale, center = Offset(23f * scale, 22f * scale))
    }
}
