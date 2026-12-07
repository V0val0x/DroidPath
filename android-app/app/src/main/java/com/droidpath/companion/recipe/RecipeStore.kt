package com.droidpath.companion.recipe

import java.io.File

/** Persistent recipe library (one JSON file, atomic replace). */
class RecipeStore(private val file: File) {

    fun load(): List<Recipe> {
        if (!file.isFile) return DefaultRecipes.all()
        return try {
            val stored = RecipeJson.decodeList(file.readText())
            // User recipes win over built-ins with the same id.
            val byId = LinkedHashMap<String, Recipe>()
            DefaultRecipes.all().forEach { byId[it.id] = it }
            stored.forEach { byId[it.id] = it }
            byId.values.toList()
        } catch (error: Exception) {
            DefaultRecipes.all()
        }
    }

    fun saveAll(recipes: List<Recipe>) {
        file.parentFile?.mkdirs()
        val temporary = File(file.parentFile, file.name + ".tmp")
        temporary.writeText(RecipeJson.encodeList(recipes))
        temporary.renameTo(file)
    }

    fun add(recipe: Recipe): List<Recipe> {
        val current = load().filterNot { it.id == recipe.id } + recipe
        saveAll(current)
        return current
    }

    fun remove(id: String): List<Recipe> {
        val current = load().filterNot { it.id == id }
        saveAll(current)
        return current
    }
}
