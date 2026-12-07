package com.droidpath.companion.recipe

import com.droidpath.companion.daemon.DaemonJson

const val RECIPE_SCHEMA_VERSION = 1

/** One executable step of a recipe. */
data class RecipeStep(
    val action: Action,
    val target: String? = null,
    val x: Int? = null,
    val y: Int? = null,
    val x2: Int? = null,
    val y2: Int? = null,
    val durationMs: Int = 250,
    val keycode: String? = null,
    val waitMs: Long = 1_000,
    val maxScrolls: Int = 3,
) {
    enum class Action(val wire: String) {
        TAP_TEXT("tap_text"),
        TAP_XY("tap_xy"),
        SWIPE("swipe"),
        KEYEVENT("keyevent"),
        WAIT("wait"),
        SNAPSHOT("snapshot"),
        ;

        companion object {
            fun fromWire(value: String): Action? = entries.firstOrNull { it.wire == value }
        }
    }

    fun toMap(): Map<String, Any?> = buildMap {
        put("action", action.wire)
        target?.let { put("target", it) }
        x?.let { put("x", it) }
        y?.let { put("y", it) }
        x2?.let { put("x2", it) }
        y2?.let { put("y2", it) }
        if (action == Action.SWIPE) put("duration_ms", durationMs)
        keycode?.let { put("keycode", it) }
        if (action == Action.WAIT) put("wait_ms", waitMs)
        if (action == Action.TAP_TEXT) put("max_scrolls", maxScrolls)
    }

    companion object {
        fun fromMap(map: Map<String, Any?>): RecipeStep? {
            val action = Action.fromWire(map["action"] as? String ?: return null) ?: return null
            return RecipeStep(
                action = action,
                target = map["target"] as? String,
                x = (map["x"] as? Number)?.toInt(),
                y = (map["y"] as? Number)?.toInt(),
                x2 = (map["x2"] as? Number)?.toInt(),
                y2 = (map["y2"] as? Number)?.toInt(),
                durationMs = (map["duration_ms"] as? Number)?.toInt() ?: 250,
                keycode = map["keycode"] as? String,
                waitMs = (map["wait_ms"] as? Number)?.toLong() ?: 1_000,
                maxScrolls = (map["max_scrolls"] as? Number)?.toInt() ?: 3,
            )
        }
    }
}

/** A saved, replayable sequence of steps. */
data class Recipe(
    val id: String,
    val name: String,
    val description: String = "",
    val steps: List<RecipeStep>,
    val schemaVersion: Int = RECIPE_SCHEMA_VERSION,
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "schema_version" to schemaVersion,
        "id" to id,
        "name" to name,
        "description" to description,
        "steps" to steps.map { it.toMap() },
    )

    companion object {
        fun fromMap(map: Map<String, Any?>): Recipe? {
            if ((map["schema_version"] as? Number)?.toInt() != RECIPE_SCHEMA_VERSION) return null
            val id = map["id"] as? String ?: return null
            val name = map["name"] as? String ?: return null
            val steps = (map["steps"] as? List<*>)
                ?.filterIsInstance<Map<String, Any?>>()
                ?.mapNotNull { RecipeStep.fromMap(it) }
                ?: return null
            if (steps.isEmpty()) return null
            return Recipe(
                id = id,
                name = name,
                description = map["description"] as? String ?: "",
                steps = steps,
                schemaVersion = RECIPE_SCHEMA_VERSION,
            )
        }
    }
}

/** Serializes recipes to and from compact JSON without extra dependencies. */
object RecipeJson {

    fun encode(recipe: Recipe): String = encodeValue(recipe.toMap())

    fun decode(raw: String): Recipe? = Recipe.fromMap(DaemonJson.parseObject(raw))

    fun encodeList(recipes: List<Recipe>): String = encodeValue(recipes.map { it.toMap() })

    fun decodeList(raw: String): List<Recipe> =
        DaemonJson.parseArray(raw).filterIsInstance<Map<String, Any?>>().mapNotNull { Recipe.fromMap(it) }

    @Suppress("UNCHECKED_CAST")
    private fun encodeValue(value: Any?): String = when (value) {
        null -> "null"
        is String -> "\"" + escape(value) + "\""
        is Boolean -> value.toString()
        is Int, is Long, is Double -> value.toString()
        is Map<*, *> -> (value as Map<String, Any?>).entries.joinToString(",", "{", "}") {
            "\"${escape(it.key)}\":${encodeValue(it.value)}"
        }
        is List<*> -> value.joinToString(",", "[", "]") { encodeValue(it) }
        else -> "\"${escape(value.toString())}\""
    }

    private fun escape(raw: String): String = buildString {
        for (c in raw) {
            when (c) {
                '\\' -> append("\\\\")
                '"' -> append("\\\"")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\t' -> append("\\t")
                else -> if (c < ' ') append("\\\\u%04x".format(c.code)) else append(c)
            }
        }
    }
}

/** Built-in recipes shipped with the app. */
object DefaultRecipes {

    fun nightLight(): Recipe = Recipe(
        id = "night-light",
        name = "Night Light",
        description = "Open Settings > Display and touch > Night Light.",
        steps = listOf(
            RecipeStep(RecipeStep.Action.KEYEVENT, keycode = "HOME"),
            RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Settings", maxScrolls = 1),
            RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Display and touch", maxScrolls = 2),
            RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Night Light", maxScrolls = 4),
            RecipeStep(RecipeStep.Action.SNAPSHOT),
        ),
    )

    fun all(): List<Recipe> = listOf(nightLight())
}
