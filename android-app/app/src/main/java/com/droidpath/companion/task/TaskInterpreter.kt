package com.droidpath.companion.task

import com.droidpath.companion.recipe.Recipe
import com.droidpath.companion.recipe.RecipeStep
import java.util.UUID

/**
 * Deterministic natural-language-ish task parser.
 *
 * The consumer MVP supports short imperative lines (Russian or English), one
 * command per line, so a plan is always explainable and reviewable before it
 * runs. Anything the current daemon cannot do (text entry, app launching by
 * package) is reported as unsupported instead of silently dropped.
 */
object TaskInterpreter {

    data class Parsed(val steps: List<RecipeStep>, val unsupported: List<String>) {
        fun toRecipe(): Recipe? {
            if (steps.isEmpty()) return null
            return Recipe(
                id = "task-" + UUID.randomUUID(),
                name = "Quick task",
                description = "One-off task",
                steps = steps,
            )
        }
    }

    private val openPrefixes = listOf("open ", "открой ", "открыть ")
    private val tapPrefixes = listOf("tap ", "нажми ", "нажать ")
    private val waitPrefixes = listOf("wait ", "подожди ", "пауза ")

    fun interpret(input: String): Parsed {
        val steps = mutableListOf<RecipeStep>()
        val unsupported = mutableListOf<String>()
        input.lines().map { it.trim() }.filter { it.isNotEmpty() }.forEach { raw ->
            val line = raw.lowercase()
            when {
                openPrefixes.any { line.startsWith(it) } -> {
                    val target = raw.substring(firstPrefix(raw, openPrefixes).length).trim()
                    if (target.isEmpty()) unsupported.add(raw)
                    else steps.add(RecipeStep(RecipeStep.Action.TAP_TEXT, target = target, maxScrolls = 3))
                }
                tapPrefixes.any { line.startsWith(it) } -> {
                    val target = raw.substring(firstPrefix(raw, tapPrefixes).length).trim()
                    if (target.isEmpty()) unsupported.add(raw)
                    else steps.add(RecipeStep(RecipeStep.Action.TAP_TEXT, target = target, maxScrolls = 0))
                }
                line in setOf("scroll down", "прокрути вниз", "scroll", "прокрути") ->
                    steps.add(RecipeStep(RecipeStep.Action.SWIPE, x = 540, y = 1800, x2 = 540, y2 = 750))
                line in setOf("scroll up", "прокрути вверх") ->
                    steps.add(RecipeStep(RecipeStep.Action.SWIPE, x = 540, y = 750, x2 = 540, y2 = 1800))
                line in setOf("back", "назад") ->
                    steps.add(RecipeStep(RecipeStep.Action.KEYEVENT, keycode = "BACK"))
                line in setOf("home", "домой") ->
                    steps.add(RecipeStep(RecipeStep.Action.KEYEVENT, keycode = "HOME"))
                line in setOf("enter", "ввод") ->
                    steps.add(RecipeStep(RecipeStep.Action.KEYEVENT, keycode = "ENTER"))
                waitPrefixes.any { line.startsWith(it) } -> {
                    val seconds = raw.substring(firstPrefix(raw, waitPrefixes).length).trim()
                        .toDoubleOrNull()
                    if (seconds == null) unsupported.add(raw)
                    else steps.add(RecipeStep(RecipeStep.Action.WAIT, waitMs = (seconds * 1000).toLong()))
                }
                line in setOf("snapshot", "скриншот", "снимок") ->
                    steps.add(RecipeStep(RecipeStep.Action.SNAPSHOT))
                else -> unsupported.add(raw)
            }
        }
        return Parsed(steps, unsupported)
    }

    private fun firstPrefix(raw: String, prefixes: List<String>): String =
        prefixes.first { raw.lowercase().startsWith(it) }
}
