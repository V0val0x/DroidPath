package com.droidpath.companion.standalone

/** Tiny JSON encoder for the frames the standalone server emits. */
object JsonOutput {

    /** A pre-encoded JSON number or literal, emitted without quotes. */
    @JvmInline
    value class Raw(val json: String)

    fun encode(value: Any?): String = when (value) {
        null -> "null"
        is Raw -> value.json
        is String -> "\"" + escape(value) + "\""
        is Boolean -> value.toString()
        is Int, is Long, is Double, is Float -> value.toString()
        is Map<*, *> -> value.entries.joinToString(",", "{", "}") { (key, item) ->
            "\"" + escape(key.toString()) + "\":" + encode(item)
        }
        is List<*> -> value.joinToString(",", "[", "]") { encode(it) }
        else -> "\"" + escape(value.toString()) + "\""
    }

    private fun escape(raw: String): String = buildString {
        for (c in raw) {
            when (c) {
                '\\' -> append("\\\\")
                '"' -> append("\\\"")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\t' -> append("\\t")
                else -> if (c < ' ') append("\\u%04x".format(c.code)) else append(c)
            }
        }
    }
}
