package com.droidpath.companion.relay

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class RelaySettingsTest {

    @Test
    fun `pairing uri carries consumer fields and not the device token`() {
        val config = RelaySettings.Config(
            relayUrl = "wss://relay.example.com",
            deviceId = "pixel 10a",
            deviceToken = "device-secret",
            clientToken = "client+secret",
        )
        val uri = RelaySettings.buildPairingUri(config)
        assertEquals(
            "droidpath://relay?url=wss%3A%2F%2Frelay.example.com&device_id=pixel+10a&token=client%2Bsecret",
            uri,
        )
        assertFalse(uri.contains("device-secret"))
    }

    @Test
    fun `configuration requires url and both tokens`() {
        assertFalse(RelaySettings.Config(relayUrl = "wss://r").isConfigured)
        assertTrue(
            RelaySettings.Config(relayUrl = "wss://r", deviceToken = "d", clientToken = "c").isConfigured,
        )
    }
}
