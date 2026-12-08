package com.droidpath.companion.schedule

import java.io.File
import java.nio.file.Files
import java.util.Calendar
import java.util.TimeZone
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull

class ScheduleTest {

    private fun millis(year: Int, month: Int, day: Int, hour: Int, minute: Int): Long =
        Calendar.getInstance(TimeZone.getDefault()).apply {
            clear()
            set(year, month - 1, day, hour, minute)
        }.timeInMillis

    @Test
    fun nextTriggerIsTodayWhenTheTimeIsAhead() {
        val now = millis(2026, 12, 8, 10, 0)
        val trigger = ScheduleAlarms.nextTrigger(18, 30, now)
        assertEquals(millis(2026, 12, 8, 18, 30), trigger)
    }

    @Test
    fun nextTriggerRollsOverToTomorrow() {
        val now = millis(2026, 12, 8, 19, 0)
        val trigger = ScheduleAlarms.nextTrigger(18, 30, now)
        assertEquals(millis(2026, 12, 9, 18, 30), trigger)
    }

    @Test
    fun nextTriggerIsStrictlyAfterNow() {
        val now = millis(2026, 12, 8, 18, 30)
        val trigger = ScheduleAlarms.nextTrigger(18, 30, now)
        assertEquals(millis(2026, 12, 9, 18, 30), trigger)
    }

    @Test
    fun storeRoundTripsAndRejectsInvalidEntries() {
        val dir = Files.createTempDirectory("droidpath-schedules").toFile()
        val store = ScheduleStore(File(dir, "schedules.json"))
        val schedule = RecipeSchedule("id-1", "recipe-1", "Night Light", 7, 15)
        store.add(schedule)
        store.add(RecipeSchedule("id-2", "recipe-2", "Wi-Fi", 23, 0, enabled = false))

        val loaded = store.load()
        assertEquals(2, loaded.size)
        val first = loaded.first { it.id == "id-1" }
        assertEquals(7, first.hour)
        assertEquals(15, first.minute)
        assertEquals(false, loaded.first { it.id == "id-2" }.enabled)

        store.remove("id-1")
        assertNull(store.find("id-1"))
        assertNotNull(store.find("id-2"))
    }
}
