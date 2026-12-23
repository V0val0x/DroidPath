package com.shadowgraph.daemon

import com.shadowgraph.daemon.transport.CommandParser
import com.shadowgraph.daemon.transport.InboundCommand
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.test.assertTrue

class CommandParserTest {

    @Test
    fun parsesTypeTextWithEscapesAndUnicode() {
        val cmd = CommandParser.parseLine(
            """{"cmd":"type_text","id":7,"text":"hi \"there\"\nПривет","press_enter":true}"""
        )
        val typed = assertIs<InboundCommand.TypeText>(cmd)
        assertEquals(7L, typed.id)
        assertEquals("hi \"there\"\nПривет", typed.text)
        assertTrue(typed.pressEnter)
    }

    @Test
    fun pressEnterDefaultsToFalse() {
        val cmd = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"hello"}""")
        val typed = assertIs<InboundCommand.TypeText>(cmd)
        assertEquals(false, typed.pressEnter)
    }

    @Test
    fun parsesAppendAndDefaultsToReplacing() {
        val append = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"a","append":true}""")
        assertTrue(assertIs<InboundCommand.TypeText>(append).append)
        val replace = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"a"}""")
        assertEquals(false, assertIs<InboundCommand.TypeText>(replace).append)
        val bad = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"a","append":1}""")
        assertEquals("invalid_append", assertIs<InboundCommand.Unknown>(bad).reason)
    }

    @Test
    fun appendingIgnoresTheHintOfAnEmptyField() {
        val injector = com.shadowgraph.daemon.input.InputInjector
        assertEquals("", injector.textToAppendTo("Search", showingHint = true))
        assertEquals("milk", injector.textToAppendTo("milk", showingHint = false))
        assertEquals("", injector.textToAppendTo(null, showingHint = false))
    }

    @Test
    fun emptyTextClearsTheFieldButCannotBeAppended() {
        val clear = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":""}""")
        assertEquals("", assertIs<InboundCommand.TypeText>(clear).text)
        val cmd = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"","append":true}""")
        val unknown = assertIs<InboundCommand.Unknown>(cmd)
        assertEquals("empty_text", unknown.reason)
        assertEquals("type_text", unknown.cmd)
        assertEquals(1L, unknown.id)
    }

    @Test
    fun rejectsTextLongerThanTheLimit() {
        val text = "x".repeat(CommandParser.MAX_TEXT_LENGTH + 1)
        val cmd = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"$text"}""")
        assertEquals("text_too_long", assertIs<InboundCommand.Unknown>(cmd).reason)
    }

    @Test
    fun rejectsMissingText() {
        val cmd = CommandParser.parseLine("""{"cmd":"type_text","id":1}""")
        assertEquals("missing_or_invalid_text", assertIs<InboundCommand.Unknown>(cmd).reason)
    }

    @Test
    fun rejectsNonBooleanPressEnter() {
        val cmd = CommandParser.parseLine("""{"cmd":"type_text","id":1,"text":"a","press_enter":"yes"}""")
        assertEquals("invalid_press_enter", assertIs<InboundCommand.Unknown>(cmd).reason)
    }

    @Test
    fun stillParsesTapAndKeyevent() {
        assertIs<InboundCommand.Tap>(CommandParser.parseLine("""{"cmd":"tap","id":2,"x":10,"y":20}"""))
        assertIs<InboundCommand.Keyevent>(CommandParser.parseLine("""{"cmd":"keyevent","id":3,"keycode":4}"""))
        assertIs<InboundCommand.Ping>(CommandParser.parseLine("""{"cmd":"ping"}"""))
    }
}
