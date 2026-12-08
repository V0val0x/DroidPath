package com.droidpath.companion.daemon

/**
 * Minimal recursive JSON parser for the daemon's NDJSON frames.
 *
 * The daemon protocol uses objects with nested objects and arrays (snapshot
 * nodes), so this is a small recursive-descent parser instead of a flat
 * key/value scanner. It fails closed: malformed input yields null/empty
 * results rather than an exception.
 *
 * No third-party dependency: the parser lives inside the app and is fully
 * unit-testable on the JVM.
 */
object DaemonJson {

    fun parse(raw: String): Any? = try {
        val parser = Parser(raw)
        val value = parser.parseValue()
        parser.skipWhitespace()
        if (!parser.atEnd()) null else value
    } catch (error: Exception) {
        null
    }

    fun parseObject(raw: String): Map<String, Any?> =
        (parse(raw) as? Map<String, Any?>) ?: emptyMap()

    fun parseArray(raw: String): List<Any?> =
        (parse(raw) as? List<Any?>) ?: emptyList()

    private class Parser(private val text: String) {
        private var index = 0

        fun atEnd(): Boolean = index >= text.length

        fun skipWhitespace() {
            while (index < text.length && text[index].isWhitespace()) index++
        }

        fun parseValue(): Any? {
            skipWhitespace()
            if (atEnd()) throw IllegalStateException("unexpected end of input")
            return when (val c = text[index]) {
                '{' -> parseObjectValue()
                '[' -> parseArrayValue()
                '"' -> parseString()
                't' -> parseLiteral("true", true)
                'f' -> parseLiteral("false", false)
                'n' -> parseLiteral("null", null)
                else -> {
                    if (c == '-' || c.isDigit()) parseNumber()
                    else throw IllegalStateException("unexpected character '$c'")
                }
            }
        }

        private fun parseObjectValue(): Map<String, Any?> {
            expect('{')
            val result = LinkedHashMap<String, Any?>()
            skipWhitespace()
            if (peek() == '}') {
                index++
                return result
            }
            while (true) {
                skipWhitespace()
                val key = parseString()
                skipWhitespace()
                expect(':')
                result[key] = parseValue()
                skipWhitespace()
                when (next()) {
                    ',' -> continue
                    '}' -> return result
                    else -> throw IllegalStateException("expected ',' or '}'")
                }
            }
        }

        private fun parseArrayValue(): List<Any?> {
            expect('[')
            val result = ArrayList<Any?>()
            skipWhitespace()
            if (peek() == ']') {
                index++
                return result
            }
            while (true) {
                result.add(parseValue())
                skipWhitespace()
                when (next()) {
                    ',' -> continue
                    ']' -> return result
                    else -> throw IllegalStateException("expected ',' or ']'")
                }
            }
        }

        private fun parseString(): String {
            expect('"')
            val builder = StringBuilder()
            while (true) {
                if (atEnd()) throw IllegalStateException("unterminated string")
                when (val c = text[index++]) {
                    '"' -> return builder.toString()
                    '\\' -> {
                        if (atEnd()) throw IllegalStateException("dangling escape")
                        when (val escaped = text[index++]) {
                            '"' -> builder.append('"')
                            '\\' -> builder.append('\\')
                            '/' -> builder.append('/')
                            'n' -> builder.append('\n')
                            't' -> builder.append('\t')
                            'r' -> builder.append('\r')
                            'b' -> builder.append('\b')
                            'f' -> builder.append('\u000C')
                            'u' -> {
                                val hex = text.substring(index, index + 4)
                                index += 4
                                builder.append(hex.toInt(16).toChar())
                            }
                            else -> throw IllegalStateException("bad escape '$escaped'")
                        }
                    }
                    else -> builder.append(c)
                }
            }
        }

        private fun parseNumber(): Number {
            val start = index
            if (!atEnd() && text[index] == '-') index++
            while (!atEnd() && text[index].isDigit()) index++
            var isDouble = false
            if (!atEnd() && text[index] == '.') {
                isDouble = true
                index++
                while (!atEnd() && text[index].isDigit()) index++
            }
            if (!atEnd() && (text[index] == 'e' || text[index] == 'E')) {
                isDouble = true
                index++
                if (!atEnd() && (text[index] == '+' || text[index] == '-')) index++
                while (!atEnd() && text[index].isDigit()) index++
            }
            val raw = text.substring(start, index)
            return if (isDouble) {
                raw.toDouble()
            } else {
                // Layout hashes are u64 and often exceed Long.MAX_VALUE; the
                // caller converts BigInteger to ULong without precision loss.
                raw.toLongOrNull() ?: java.math.BigInteger(raw)
            }
        }

        private fun parseLiteral(literal: String, value: Any?): Any? {
            if (!text.startsWith(literal, index)) throw IllegalStateException("bad literal")
            index += literal.length
            return value
        }

        private fun expect(c: Char) {
            if (atEnd() || text[index] != c) throw IllegalStateException("expected '$c'")
            index++
        }

        private fun peek(): Char = text[index]

        private fun next(): Char {
            if (atEnd()) throw IllegalStateException("unexpected end of input")
            return text[index++]
        }
    }
}
