package com.droidpath.companion.recipe

import com.droidpath.companion.daemon.DaemonJson
import java.io.File
import java.time.Instant

/** One executed action, kept for the user-visible history. */
data class AuditEntry(
    val timestamp: Long,
    val recipe: String,
    val action: String,
    val target: String,
    val result: String,
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "ts" to timestamp,
        "time" to Instant.ofEpochMilli(timestamp).toString(),
        "recipe" to recipe,
        "action" to action,
        "target" to target,
        "result" to result,
    )

    companion object {
        fun fromMap(map: Map<String, Any?>): AuditEntry? {
            val ts = (map["ts"] as? Number)?.toLong() ?: return null
            return AuditEntry(
                timestamp = ts,
                recipe = map["recipe"] as? String ?: "",
                action = map["action"] as? String ?: "",
                target = map["target"] as? String ?: "",
                result = map["result"] as? String ?: "",
            )
        }
    }
}

/**
 * Append-only JSONL audit log.
 *
 * Every executed step is recorded, including blocked and failed ones, so the
 * user can always see what the automation did. The file never contains raw
 * screen text beyond the tapped label, and no credentials.
 */
class AuditLog(private val file: File, private val maxEntries: Int = 400) {

    fun append(entry: AuditEntry) {
        file.parentFile?.mkdirs()
        file.appendText(encode(entry) + "\n")
    }

    fun appendRun(recipeName: String, result: RunResult) {
        result.steps.forEach { step ->
            append(
                AuditEntry(
                    timestamp = System.currentTimeMillis(),
                    recipe = recipeName,
                    action = step.description,
                    target = "",
                    result = if (step.ok) "ok: ${step.detail}" else "failed: ${step.detail}",
                ),
            )
        }
        if (result is RunResult.NeedsConfirmation) {
            append(
                AuditEntry(
                    timestamp = System.currentTimeMillis(),
                    recipe = recipeName,
                    action = "confirmation required",
                    target = result.label,
                    result = "blocked",
                ),
            )
        }
    }

    fun entries(limit: Int = 50): List<AuditEntry> {
        if (!file.isFile) return emptyList()
        return file.readLines()
            .mapNotNull { line -> AuditEntry.fromMap(DaemonJson.parseObject(line)) }
            .takeLast(maxEntries)
            .takeLast(limit)
            .reversed()
    }

    fun clear() {
        if (file.isFile) file.delete()
    }

    private fun encode(entry: AuditEntry): String {
        val map = entry.toMap()
        return map.entries.joinToString(",", "{", "}") { (key, value) ->
            "\"$key\":${if (value is Number) value else "\"${escape(value.toString())}\""}"
        }
    }

    private fun escape(raw: String): String = raw
        .replace("\\", "\\\\")
        .replace("\"", "\\\"")
        .replace("\n", "\\n")
}
