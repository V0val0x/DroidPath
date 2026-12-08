package com.droidpath.companion.schedule

import com.droidpath.companion.daemon.DaemonJson
import com.droidpath.companion.standalone.JsonOutput
import java.io.File
import java.util.UUID

/** A daily alarm that runs one saved recipe. */
data class RecipeSchedule(
    val id: String,
    val recipeId: String,
    val recipeName: String,
    val hour: Int,
    val minute: Int,
    val enabled: Boolean = true,
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "id" to id,
        "recipe_id" to recipeId,
        "recipe_name" to recipeName,
        "hour" to hour,
        "minute" to minute,
        "enabled" to enabled,
    )

    companion object {
        fun fromMap(map: Map<*, *>): RecipeSchedule? {
            val id = map["id"] as? String ?: return null
            val recipeId = map["recipe_id"] as? String ?: return null
            val hour = (map["hour"] as? Number)?.toInt() ?: return null
            val minute = (map["minute"] as? Number)?.toInt() ?: return null
            if (hour !in 0..23 || minute !in 0..59) return null
            return RecipeSchedule(
                id = id,
                recipeId = recipeId,
                recipeName = map["recipe_name"] as? String ?: "",
                hour = hour,
                minute = minute,
                enabled = map["enabled"] as? Boolean ?: true,
            )
        }

        fun newId(): String = UUID.randomUUID().toString()
    }
}

/** JSON-backed schedule list, stored next to the recipes. */
class ScheduleStore(private val file: File) {

    @Synchronized
    fun load(): List<RecipeSchedule> {
        if (!file.isFile) return emptyList()
        return try {
            val root = DaemonJson.parseObject(file.readText())
            (root["schedules"] as? List<*>).orEmpty().mapNotNull { item ->
                RecipeSchedule.fromMap(item as? Map<*, *> ?: return@mapNotNull null)
            }
        } catch (error: Exception) {
            emptyList()
        }
    }

    @Synchronized
    fun save(schedules: List<RecipeSchedule>) {
        file.parentFile?.mkdirs()
        val temp = File(file.parentFile, "${file.name}.tmp")
        temp.writeText(JsonOutput.encode(mapOf("schedules" to schedules.map { it.toMap() })))
        if (!temp.renameTo(file)) {
            file.writeText(temp.readText())
            temp.delete()
        }
    }

    @Synchronized
    fun add(schedule: RecipeSchedule): List<RecipeSchedule> =
        (load().filterNot { it.id == schedule.id } + schedule).also(::save)

    @Synchronized
    fun remove(id: String): List<RecipeSchedule> =
        load().filterNot { it.id == id }.also(::save)

    @Synchronized
    fun find(id: String): RecipeSchedule? = load().firstOrNull { it.id == id }
}
