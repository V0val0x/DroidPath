package com.droidpath.companion.daemon

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class DaemonJsonTest {

    @Test
    fun `parses a hello frame`() {
        val frame = DaemonJson.parseObject(
            """{"type":"hello","protocol_version":1,"format":"ndjson/1","sdk_int":37,"device_model":"Pixel 10a","daemon_version":"2.4.0"}"""
        )
        assertEquals("hello", frame["type"])
        assertEquals("ndjson/1", frame["format"])
        assertEquals(37L, frame["sdk_int"])
        assertEquals("Pixel 10a", frame["device_model"])
    }

    @Test
    fun `parses a pong frame`() {
        val frame = DaemonJson.parseObject("""{"type":"pong","ts_ms":123}""")
        assertEquals("pong", frame["type"])
        assertEquals(123L, frame["ts_ms"])
    }

    @Test
    fun `parses booleans, nulls and arrays`() {
        val frame = DaemonJson.parseObject(
            """{"ok":true,"missing":null,"items":[1,2,3],"labels":["a","b"]}"""
        )
        assertEquals(true, frame["ok"])
        assertNull(frame["missing"])
        assertEquals(listOf(1L, 2L, 3L), frame["items"])
        assertEquals(listOf("a", "b"), frame["labels"])
    }

    @Test
    fun `handles escaped strings`() {
        val frame = DaemonJson.parseObject("""{"text":"line1\nline2","quote":"say \"hi\""}""")
        assertEquals("line1\nline2", frame["text"])
        assertEquals("say \"hi\"", frame["quote"])
    }

    @Test
    fun `fails closed on malformed input`() {
        assertTrue(DaemonJson.parseObject("").isEmpty())
        assertTrue(DaemonJson.parseObject("not json").isEmpty())
        assertTrue(DaemonJson.parseObject("{broken").isEmpty())
        // Value separators without a valid value yield an unusable frame.
        assertTrue(DaemonJson.parseObject("""{"a":,}""").isEmpty())
    }

    @Test
    fun `survives a snapshot with nested nodes`() {
        val frame = DaemonJson.parseObject(
            """{"type":"snapshot","seq":42,"node_count":2,"nodes":[{"text":"Settings"},{"text":"Display"}]}"""
        )
        assertEquals("snapshot", frame["type"])
        assertEquals(42L, frame["seq"])
        assertEquals(2L, frame["node_count"])
        assertTrue(frame["nodes"] is List<*>)
    }
}
