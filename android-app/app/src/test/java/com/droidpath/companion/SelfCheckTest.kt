package com.droidpath.companion

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class SelfCheckTest {

    @Test
    fun `passes when all required assets are readable`() {
        val result = SelfCheck.run { true }

        assertTrue(result.passed)
        assertTrue(result.missing.isEmpty())
    }

    @Test
    fun `fails and reports missing assets when a required asset is absent`() {
        val missingAsset = SelfCheck.requiredAssets.first()

        val result = SelfCheck.run { name -> name != missingAsset }

        assertFalse(result.passed)
        assertEquals(listOf(missingAsset), result.missing)
    }

    @Test
    fun `requires the bundled protocol notes asset`() {
        assertEquals(listOf("protocol/ndjson-notes.txt"), SelfCheck.requiredAssets)
    }
}
