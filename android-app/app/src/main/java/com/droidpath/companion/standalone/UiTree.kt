package com.droidpath.companion.standalone

/** Minimal accessibility node view so tree building is JVM-testable. */
interface NodeSource {
    val text: String
    val contentDesc: String
    val resourceId: String
    val className: String
    val bounds: IntArray
    val clickable: Boolean
    val scrollable: Boolean
    val editable: Boolean
    val focused: Boolean
    val checked: Boolean
    val enabled: Boolean
    val children: List<NodeSource>
}

/** One node of a standalone snapshot, in the daemon's wire shape. */
data class UiNode(
    val index: Int,
    val text: String,
    val contentDesc: String,
    val resourceId: String,
    val className: String,
    val packageName: String,
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
    val clickable: Boolean,
    val scrollable: Boolean,
    val editable: Boolean,
    val focused: Boolean,
    val checked: Boolean,
    val enabled: Boolean,
    val depth: Int,
    val parentId: Long?,
    val childIndex: Int,
    val nodeId: Long,
) {
    val centerX: Int get() = (left + right) / 2
    val centerY: Int get() = (top + bottom) / 2
    val bounds: String get() = "[$left,$top][$right,$bottom]"
    val label: String get() = text.ifEmpty { contentDesc }

    fun toWire(): Map<String, Any?> = mapOf(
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
        "node_id" to nodeId,
        "parent_id" to parentId,
        "window_id" to 0,
        "child_index" to childIndex,
        "depth" to depth,
        "package_name" to packageName,
        "editable" to editable,
        "focused" to focused,
        "checked" to checked,
        "enabled" to enabled,
        "visible" to true,
    )
}

/** Flattens a node tree into the daemon's ordered node list. */
object AccessibilityTreeBuilder {

    const val MAX_DEPTH = 48

    fun build(root: NodeSource, packageName: String, maxDepth: Int = MAX_DEPTH): List<UiNode> {
        val out = ArrayList<UiNode>()
        fun visit(node: NodeSource, depth: Int, parent: UiNode?, childIndex: Int) {
            if (depth > maxDepth) return
            val b = node.bounds
            val nodeId = out.size + 1L
            val ui = UiNode(
                index = out.size,
                text = node.text,
                contentDesc = node.contentDesc,
                resourceId = node.resourceId,
                className = node.className,
                packageName = packageName,
                left = b[0],
                top = b[1],
                right = b[2],
                bottom = b[3],
                clickable = node.clickable,
                scrollable = node.scrollable,
                editable = node.editable,
                focused = node.focused,
                checked = node.checked,
                enabled = node.enabled,
                depth = depth,
                parentId = parent?.nodeId,
                childIndex = childIndex,
                nodeId = nodeId,
            )
            out.add(ui)
            node.children.forEachIndexed { index, child -> visit(child, depth + 1, ui, index) }
        }
        visit(root, 0, null, 0)
        return out
    }
}
