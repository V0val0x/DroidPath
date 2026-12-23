package com.droidpath.companion.daemon

/** One accessibility node from a daemon snapshot. */
data class SnapshotNode(
    val index: Int,
    val text: String,
    val contentDesc: String,
    val resourceId: String,
    val className: String,
    val bounds: String,
    val centerX: Int,
    val centerY: Int,
    val clickable: Boolean,
    val scrollable: Boolean,
    val editable: Boolean,
    val packageName: String,
) {
    /** Best human label: visible text, then content description. */
    val label: String get() = text.ifEmpty { contentDesc }

    /** The label of a text field may be what someone typed, so it is never saved. */
    val isTextField: Boolean
        get() = editable || TEXT_FIELD_CLASSES.any { it in className.substringAfterLast('.') }

    /** Wire-shaped JSON used by the JNI screen hasher. */
    fun toHashJson(): Map<String, Any?> = mapOf(
        "index" to index,
        "text" to text,
        "resource_id" to resourceId,
        "content_desc" to contentDesc,
        "class" to className,
        "clickable" to clickable,
        "scrollable" to scrollable,
        "bounds" to bounds,
        "center_x" to centerX,
        "center_y" to centerY,
        "package_name" to packageName,
        "editable" to editable,
        "visible" to true,
    )

    companion object {
        private val TEXT_FIELD_CLASSES = listOf("EditText", "AutoComplete", "TextField")

        fun from(frame: Map<String, Any?>): SnapshotNode? {
            val bounds = frame["bounds"] as? String ?: return null
            return SnapshotNode(
                index = (frame["index"] as? Number)?.toInt() ?: 0,
                text = frame["text"] as? String ?: "",
                contentDesc = frame["content_desc"] as? String ?: "",
                resourceId = frame["resource_id"] as? String ?: "",
                className = frame["class"] as? String ?: "",
                bounds = bounds,
                centerX = (frame["center_x"] as? Number)?.toInt() ?: 0,
                centerY = (frame["center_y"] as? Number)?.toInt() ?: 0,
                clickable = frame["clickable"] as? Boolean ?: false,
                scrollable = frame["scrollable"] as? Boolean ?: false,
                editable = frame["editable"] as? Boolean ?: false,
                packageName = frame["package_name"] as? String ?: "",
            )
        }

        /** Full snapshot payload -> typed nodes (malformed entries skipped). */
        fun listFrom(snapshot: Map<String, Any?>): List<SnapshotNode> {
            val raw = snapshot["nodes"] as? List<*> ?: return emptyList()
            return raw.filterIsInstance<Map<String, Any?>>().mapNotNull { from(it) }
        }
    }
}
