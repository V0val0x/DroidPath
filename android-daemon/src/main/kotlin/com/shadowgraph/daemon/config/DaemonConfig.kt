package com.shadowgraph.daemon.config

data class DaemonConfig(
    val port: Int = DEFAULT_PORT,
    val debounceMs: Long = DEFAULT_DEBOUNCE_MS,
    val maxDepth: Int = DEFAULT_MAX_DEPTH,
    val heartbeatMs: Long = DEFAULT_HEARTBEAT_MS,
    val includeUnimportant: Boolean = false,
    val includeInvisible: Boolean = false,
    val meaningfulOnly: Boolean = false,
    val watchStdin: Boolean = true,
    val clientQueueCapacity: Int = DEFAULT_CLIENT_QUEUE_CAPACITY,
    val connectRetries: Int = DEFAULT_CONNECT_RETRIES,
    val connectRetryDelayMs: Long = DEFAULT_CONNECT_RETRY_DELAY_MS,
    val waitBoot: Boolean = false,
    val allowUiAutomationRelease: Boolean = false,
    val verbose: Boolean = false,
    val relayUrl: String? = null,
    val relayDeviceId: String? = null,
    val relayToken: String? = null
) {
    init {
        require(port == 0 || port in 1024..65535) { "port must be 0 (ephemeral) or in 1024..65535, got $port" }
        require(debounceMs in 0L..5000L) { "debounceMs must be in 0..5000, got $debounceMs" }
        require(maxDepth in 1..256) { "maxDepth must be in 1..256, got $maxDepth" }
        require(heartbeatMs in 500L..60000L) { "heartbeatMs must be in 500..60000, got $heartbeatMs" }
        require(clientQueueCapacity in 4..1024) { "clientQueueCapacity must be in 4..1024, got $clientQueueCapacity" }
        require(connectRetries in 0..30) { "connectRetries must be in 0..30, got $connectRetries" }
        require(connectRetryDelayMs in 50L..5000L) { "connectRetryDelayMs must be in 50..5000, got $connectRetryDelayMs" }
        val url = relayUrl?.trim()?.takeIf { it.isNotEmpty() }
        if (url != null) {
            require(url.startsWith("ws://") || url.startsWith("wss://")) {
                "relayUrl must start with ws:// or wss://"
            }
            require(!relayDeviceId.isNullOrBlank()) { "relayDeviceId is required with relayUrl" }
            require(!relayToken.isNullOrBlank()) { "relayToken is required with relayUrl" }
        }
    }

    companion object {
        const val DEFAULT_PORT = 27189
        const val DEFAULT_DEBOUNCE_MS = 20L
        const val DEFAULT_MAX_DEPTH = 48
        const val DEFAULT_HEARTBEAT_MS = 5000L
        const val DEFAULT_CLIENT_QUEUE_CAPACITY = 32
        const val DEFAULT_CONNECT_RETRIES = 8
        const val DEFAULT_CONNECT_RETRY_DELAY_MS = 500L

        fun parse(args: Array<String>): DaemonConfig {
            var port = DEFAULT_PORT
            var debounceMs = DEFAULT_DEBOUNCE_MS
            var maxDepth = DEFAULT_MAX_DEPTH
            var heartbeatMs = DEFAULT_HEARTBEAT_MS
            var includeUnimportant = false
            var includeInvisible = false
            var meaningfulOnly = false
            var watchStdin = true
            var clientQueueCapacity = DEFAULT_CLIENT_QUEUE_CAPACITY
            var connectRetries = DEFAULT_CONNECT_RETRIES
            var connectRetryDelayMs = DEFAULT_CONNECT_RETRY_DELAY_MS
            var waitBoot = false
            var verbose = false
            var allowUiAutomationRelease = false
            var relayUrl = System.getenv("DROIDPATH_RELAY_URL")?.trim()?.takeIf { it.isNotEmpty() }
            var relayDeviceId = System.getenv("DROIDPATH_RELAY_DEVICE_ID")?.trim()?.takeIf { it.isNotEmpty() }
            var relayToken = System.getenv("DROIDPATH_RELAY_DEVICE_TOKEN")?.trim()?.takeIf { it.isNotEmpty() }

            var i = 0
            while (i < args.size) {
                val arg = args[i]
                val eqIdx = arg.indexOf('=')
                val key: String
                val inlineVal: String?
                if (eqIdx > 0 && arg.startsWith("--")) {
                    key = arg.substring(0, eqIdx)
                    inlineVal = arg.substring(eqIdx + 1)
                } else {
                    key = arg
                    inlineVal = null
                }

                fun nextValue(): String {
                    if (inlineVal != null) return inlineVal
                    if (i + 1 >= args.size) {
                        throw IllegalArgumentException("Missing value for argument $key")
                    }
                    i += 1
                    return args[i]
                }

                when (key) {
                    "--port" -> port = nextValue().toIntOrNull()
                        ?: throw IllegalArgumentException("Invalid --port value")
                    "--debounce-ms" -> debounceMs = nextValue().toLongOrNull()
                        ?: throw IllegalArgumentException("Invalid --debounce-ms value")
                    "--max-depth" -> maxDepth = nextValue().toIntOrNull()
                        ?: throw IllegalArgumentException("Invalid --max-depth value")
                    "--heartbeat-ms" -> heartbeatMs = nextValue().toLongOrNull()
                        ?: throw IllegalArgumentException("Invalid --heartbeat-ms value")
                    "--queue-capacity" -> clientQueueCapacity = nextValue().toIntOrNull()
                        ?: throw IllegalArgumentException("Invalid --queue-capacity value")
                    "--connect-retries" -> connectRetries = nextValue().toIntOrNull()
                        ?: throw IllegalArgumentException("Invalid --connect-retries value")
                    "--connect-retry-delay-ms" -> connectRetryDelayMs = nextValue().toLongOrNull()
                        ?: throw IllegalArgumentException("Invalid --connect-retry-delay-ms value")
                    "--wait-boot" -> waitBoot = parseBoolFlag(key, inlineVal)
                    "--allow-uiautomation-release" ->
                        allowUiAutomationRelease = parseBoolFlag(key, inlineVal)
                    "--include-unimportant" -> includeUnimportant = parseBoolFlag(key, inlineVal)
                    "--include-invisible" -> includeInvisible = parseBoolFlag(key, inlineVal)
                    "--meaningful-only" -> meaningfulOnly = parseBoolFlag(key, inlineVal)
                    "--no-stdin-watchdog" -> watchStdin = !parseBoolFlag(key, inlineVal)
                    "--verbose" -> verbose = parseBoolFlag(key, inlineVal)
                    "--relay" -> relayUrl = nextValue()
                    "--device-id", "--relay-device-id" -> relayDeviceId = nextValue()
                    "--relay-token" -> relayToken = nextValue()
                    "--help", "-h" -> throw HelpRequestedException()
                    else -> throw IllegalArgumentException("Unknown argument: $arg")
                }
                i += 1
            }

            return DaemonConfig(
                port = port,
                debounceMs = debounceMs,
                maxDepth = maxDepth,
                heartbeatMs = heartbeatMs,
                includeUnimportant = includeUnimportant,
                includeInvisible = includeInvisible,
                meaningfulOnly = meaningfulOnly,
                watchStdin = watchStdin,
                clientQueueCapacity = clientQueueCapacity,
                connectRetries = connectRetries,
                connectRetryDelayMs = connectRetryDelayMs,
                waitBoot = waitBoot,
                allowUiAutomationRelease = allowUiAutomationRelease,
                verbose = verbose,
                relayUrl = relayUrl,
                relayDeviceId = relayDeviceId,
                relayToken = relayToken
            )
        }

        fun usage(): String = buildString {
            appendLine("Usage: app_process / com.shadowgraph.daemon.DaemonMain [options]")
            appendLine("  --port=<0|1024..65535>           Loopback TCP port; 0 selects an ephemeral port (default: $DEFAULT_PORT)")
            appendLine("  --debounce-ms=<0..5000>          Event coalescing window in ms (default: $DEFAULT_DEBOUNCE_MS)")
            appendLine("  --max-depth=<1..256>             Max UI tree traversal depth (default: $DEFAULT_MAX_DEPTH)")
            appendLine("  --heartbeat-ms=<500..60000>      Heartbeat frame interval in ms (default: $DEFAULT_HEARTBEAT_MS)")
            appendLine("  --queue-capacity=<4..1024>       Per-client outbound frame queue (default: $DEFAULT_CLIENT_QUEUE_CAPACITY)")
            appendLine("  --connect-retries=<0..30>        UiAutomation connect retries for headless/emulator boot (default: $DEFAULT_CONNECT_RETRIES)")
            appendLine("  --connect-retry-delay-ms=<50..5000> Initial backoff delay between connect retries (default: $DEFAULT_CONNECT_RETRY_DELAY_MS)")
            appendLine("  --wait-boot                      Wait for sys.boot_completed=1 before connecting UiAutomation")
            appendLine("  --allow-uiautomation-release     Allow release_uiautomation to hand UiAutomation to uiautomator")
            appendLine("  --include-unimportant            Include non-important accessibility views")
            appendLine("  --include-invisible              Include invisible-to-user nodes")
            appendLine("  --meaningful-only                Filter to interactive/text/resourceId nodes (AndroidUINode style)")
            appendLine("  --no-stdin-watchdog              Disable stdin EOF auto-shutdown (for detached mode)")
            appendLine("  --verbose                        Emit diagnostic logs to stderr")
            appendLine("  --relay=<ws://|wss://url>        Tunnel the daemon through a WebSocket relay for NAT traversal")
            appendLine("  --device-id=<id>                 Device id registered on the relay (or DROIDPATH_RELAY_DEVICE_ID)")
            appendLine("  --relay-token=<token>            Relay device token (or DROIDPATH_RELAY_DEVICE_TOKEN)")
        }

        private fun parseBoolFlag(key: String, inlineVal: String?): Boolean {
            if (inlineVal == null) return true
            return inlineVal.toBooleanStrictOrNull()
                ?: throw IllegalArgumentException("Invalid boolean value for $key: $inlineVal")
        }
    }

    class HelpRequestedException : RuntimeException("Help requested")
}
