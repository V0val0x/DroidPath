package com.droidpath.companion.relay

import android.content.Context
import androidx.core.content.edit

/**
 * Relay pairing settings stored on the phone.
 *
 * Device token authenticates this phone to the relay; the client token is what
 * a laptop uses with `droidpath-mcp --relay`. Both are shown in Developer mode,
 * and the client side is encoded in the pairing QR.
 */
class RelaySettings(context: Context) {

    private val prefs = context.getSharedPreferences("relay", Context.MODE_PRIVATE)

    data class Config(
        val relayUrl: String = "",
        val deviceId: String = "android-device",
        val deviceToken: String = "",
        val clientToken: String = "",
    ) {
        val isConfigured: Boolean
            get() = relayUrl.isNotBlank() && deviceToken.isNotBlank() && clientToken.isNotBlank()
    }

    fun load(): Config = Config(
        relayUrl = prefs.getString(KEY_URL, "") ?: "",
        deviceId = prefs.getString(KEY_DEVICE_ID, "android-device") ?: "android-device",
        deviceToken = prefs.getString(KEY_DEVICE_TOKEN, "") ?: "",
        clientToken = prefs.getString(KEY_CLIENT_TOKEN, "") ?: "",
    )

    fun save(config: Config) {
        prefs.edit {
            putString(KEY_URL, config.relayUrl.trim())
            putString(KEY_DEVICE_ID, config.deviceId.trim())
            putString(KEY_DEVICE_TOKEN, config.deviceToken.trim())
            putString(KEY_CLIENT_TOKEN, config.clientToken.trim())
        }
    }

    /** Content of the pairing QR read by the laptop. */
    fun pairingUri(config: Config = load()): String = buildPairingUri(config)

    companion object {
        /**
         * Pure pairing URI builder, shared by the QR screen and unit tests.
         * Contains only the consumer-side credentials, never the device token.
         */
        fun buildPairingUri(config: Config): String =
            "droidpath://relay?url=${encode(config.relayUrl)}" +
                "&device_id=${encode(config.deviceId)}" +
                "&token=${encode(config.clientToken)}"

        private fun encode(value: String): String =
            java.net.URLEncoder.encode(value, "UTF-8")

        private const val KEY_URL = "relay_url"
        private const val KEY_DEVICE_ID = "device_id"
        private const val KEY_DEVICE_TOKEN = "device_token"
        private const val KEY_CLIENT_TOKEN = "client_token"
    }
}
