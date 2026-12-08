package com.droidpath.companion.standalone

import com.droidpath.companion.daemon.DaemonJson

/** One inbound NDJSON command for the standalone accessibility daemon. */
sealed interface StandaloneCommand {
    data object Snapshot : StandaloneCommand
    data object Ping : StandaloneCommand
    data class Tap(val x: Int, val y: Int, val id: Long) : StandaloneCommand
    data class Swipe(
        val x1: Int,
        val y1: Int,
        val x2: Int,
        val y2: Int,
        val durationMs: Int,
        val holdMs: Int,
        val id: Long,
    ) : StandaloneCommand
    data class Keyevent(val keycode: Int, val id: Long) : StandaloneCommand
    data class TypeText(val text: String, val pressEnter: Boolean, val id: Long) : StandaloneCommand
    data object Shutdown : StandaloneCommand
    data class Unknown(val reason: String, val id: Long?) : StandaloneCommand

    companion object {
        const val MAX_COORD = 16_384
        const val MAX_TEXT_LENGTH = 1_000
        const val DEFAULT_SWIPE_DURATION_MS = 145
        const val DEFAULT_SWIPE_HOLD_MS = 25

        fun parse(line: String): StandaloneCommand {
            val fields = DaemonJson.parseObject(line)
            if (fields.isEmpty()) return Unknown("malformed_json", null)
            val id = (fields["id"] as? Number)?.toLong() ?: 0L
            return when (val cmd = fields["cmd"] as? String) {
                null -> Unknown("missing_cmd", id)
                "snapshot" -> Snapshot
                "ping" -> Ping
                "shutdown" -> Shutdown
                "tap" -> {
                    val x = coordinate(fields["x"])
                    val y = coordinate(fields["y"])
                    if (x == null || y == null) Unknown("missing_or_invalid_coordinate", id) else Tap(x, y, id)
                }
                "swipe" -> {
                    val x1 = coordinate(fields["x1"])
                    val y1 = coordinate(fields["y1"])
                    val x2 = coordinate(fields["x2"])
                    val y2 = coordinate(fields["y2"])
                    if (x1 == null || y1 == null || x2 == null || y2 == null) {
                        Unknown("missing_or_invalid_coordinate", id)
                    } else {
                        val duration = (fields["duration_ms"] as? Number)?.toInt()
                            ?.coerceIn(10, 10_000) ?: DEFAULT_SWIPE_DURATION_MS
                        val hold = (fields["hold_ms"] as? Number)?.toInt()
                            ?.coerceIn(0, 1_000) ?: DEFAULT_SWIPE_HOLD_MS
                        Swipe(x1, y1, x2, y2, duration, hold, id)
                    }
                }
                "keyevent" -> {
                    val keycode = (fields["keycode"] as? Number)?.toInt()
                    if (keycode == null || keycode !in 1..1024) {
                        Unknown("keycode_out_of_range", id)
                    } else {
                        Keyevent(keycode, id)
                    }
                }
                "type_text" -> {
                    val text = fields["text"] as? String
                    when {
                        text == null -> Unknown("missing_or_invalid_text", id)
                        text.isEmpty() -> Unknown("empty_text", id)
                        text.length > MAX_TEXT_LENGTH -> Unknown("text_too_long", id)
                        fields["press_enter"] != null && fields["press_enter"] !is Boolean ->
                            Unknown("invalid_press_enter", id)
                        else -> TypeText(text, fields["press_enter"] as? Boolean ?: false, id)
                    }
                }
                else -> Unknown("unknown_cmd:$cmd", id)
            }
        }

        private fun coordinate(value: Any?): Int? =
            (value as? Number)?.toInt()?.takeIf { it in 0..MAX_COORD }
    }
}
