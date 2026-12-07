package com.droidpath.companion.daemon

/**
 * Minimal JSON object parser for the daemon's NDJSON frames.
 *
 * The daemon protocol uses flat objects with string/number/boolean/array
 * values. This parser is intentionally tiny: it lives inside the app, has no
 * third-party dependency, and only implements what the Companion status UI
 * needs (type/protocol_version/format/...). It fails closed: any malformed
 * input yields an empty map rather than a crash.
 */
object DaemonJson {

    fun parseObject(line: String): Map<String, Any?> {
        val trimmed = line.trim()
        if (trimmed.isEmpty() || !trimmed.startsWith("{") || !trimmed.endsWith("}")) {
            return emptyMap()
        }
        val body = trimmed.substring(1, trimmed.length - 1)
        val result = mutableMapOf<String, Any?>()
        var i = 0
        while (i < body.length) {
            // skip whitespace and separators
            while (i < body.length && (body[i] == ',' || body[i] == ' ')) i++
            if (i >= body.length) break
            if (body[i] != '"') break
            // parse key
            val keyEnd = findStringEnd(body, i)
            if (keyEnd < 0) return emptyMap()
            val key = unescape(body.substring(i + 1, keyEnd))
            i = keyEnd + 1
            while (i < body.length && body[i] == ' ') i++
            if (i >= body.length || body[i] != ':') return emptyMap()
            i++
            while (i < body.length && body[i] == ' ') i++
            // parse value
            when {
                i < body.length && body[i] == '"' -> {
                    val end = findStringEnd(body, i)
                    if (end < 0) return emptyMap()
                    result[key] = unescape(body.substring(i + 1, end))
                    i = end + 1
                }
                i < body.length && body[i] == '[' -> {
                    val end = findArrayEnd(body, i)
                    if (end < 0) return emptyMap()
                    result[key] = parseArray(body.substring(i + 1, end))
                    i = end + 1
                }
                else -> {
                    val end = findScalarEnd(body, i)
                    if (end < 0 || end == i) return emptyMap()
                    result[key] = parseScalar(body.substring(i, end).trim())
                    i = end
                }
            }
        }
        return result
    }

    private fun findStringEnd(s: String, start: Int): Int {
        var i = start + 1
        while (i < s.length) {
            when (s[i]) {
                '\\' -> i += 2
                '"' -> return i
                else -> i++
            }
        }
        return -1
    }

    private fun findArrayEnd(s: String, start: Int): Int {
        var depth = 0
        var i = start
        while (i < s.length) {
            when (s[i]) {
                '"' -> {
                    val end = findStringEnd(s, i)
                    if (end < 0) return -1
                    i = end
                }
                '[' -> depth++
                ']' -> {
                    depth--
                    if (depth == 0) return i
                }
            }
            i++
        }
        return -1
    }

    private fun findScalarEnd(s: String, start: Int): Int {
        var i = start
        while (i < s.length && s[i] != ',' && s[i] != '}') i++
        return i
    }

    private fun parseArray(body: String): List<Any?> =
        body.split(',').filter { it.isNotBlank() }.map { parseScalar(it.trim()) }

    private fun parseScalar(raw: String): Any? = when {
        raw.startsWith("\"") && raw.endsWith("\"") -> unescape(raw.substring(1, raw.length - 1))
        raw == "true" -> true
        raw == "false" -> false
        raw == "null" -> null
        raw.toLongOrNull() != null -> raw.toLong()
        raw.toDoubleOrNull() != null -> raw.toDouble()
        else -> raw
    }

    private fun unescape(raw: String): String =
        raw.replace("\\\"", "\"")
            .replace("\\\\", "\\")
            .replace("\\n", "\n")
            .replace("\\t", "\t")
}
