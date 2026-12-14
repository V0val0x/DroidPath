package com.droidpath.companion.recipe

/**
 * Flags actions whose label suggests an irreversible or costly side effect.
 *
 * The daemon and the MCP layer already gate hazardous actions; the Companion
 * duplicates the check locally so a recipe can never silently tap "Delete",
 * "Pay", "Send" or "Uninstall" just because the label matched a target string.
 */
object HazardClassifier {

    private val patterns = listOf(
        Regex("(?i)\\b(delete|remove|uninstall|erase|wipe|factory[ _]reset|reset all|destroy|revoke|deactivate|terminate|purge)\\b"),
        Regex("(?i)\\b(pay|purchase|buy|place order|confirm order|complete order|transfer|send money|subscribe|charge)\\b"),
        Regex("(?i)(удал|стереть|сброс|отвязать|деактивировать|оплат|купить|переве|подписаться|списать)"),
        // Whole label only, so "Send feedback" stays free to tap.
        Regex("^(send|отправить)( ((end-to-end )?encrypted )?(now|message|sms|mms|text|e-?mail|mail|reply|voice message|photo|file|invitation|сейчас|сообщение|смс|письмо|ответ|голосовое( сообщение)?|фото|файл|приглашение))?$"),
    )

    fun isHazardous(label: String): Boolean {
        // Lowercase first: Java's (?i) only folds ASCII unless UNICODE_CASE is
        // set, and hazard labels can be Cyrillic.
        val trimmed = label.trim().lowercase()
        if (trimmed.isEmpty()) return false
        return patterns.any { it.containsMatchIn(trimmed) }
    }
}
