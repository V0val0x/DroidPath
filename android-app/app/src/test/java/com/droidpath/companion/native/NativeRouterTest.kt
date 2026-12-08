package com.droidpath.companion.native

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class NativeRouterTest {

    @Test
    fun `falls back gracefully when the native library is absent`() {
        // The JVM test runtime has no Android .so: the object must not throw.
        if (!NativeRouter.isAvailable) {
            assertEquals("unavailable", NativeRouter.version())
        }
        assertEquals(5, NativeRouter.add(2, 3))
        if (!NativeRouter.isAvailable) {
            assertEquals(null, NativeRouter.shortestPath("{}", 1uL, 2uL))
        }
        assertTrue(NativeRouter.isAvailable || NativeRouter.version() == "unavailable")
    }
}
