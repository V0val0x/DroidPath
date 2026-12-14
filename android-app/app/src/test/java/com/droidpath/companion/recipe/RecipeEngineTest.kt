package com.droidpath.companion.recipe

import com.droidpath.companion.daemon.SnapshotNode
import com.droidpath.companion.task.TaskInterpreter
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class RecipeEngineTest {

    private fun node(label: String, x: Int = 100, y: Int = 200, clickable: Boolean = true) =
        SnapshotNode(
            index = 0,
            text = label,
            contentDesc = "",
            resourceId = "",
            className = "android.widget.TextView",
            bounds = "[0,0][1080,2400]",
            centerX = x,
            centerY = y,
            clickable = clickable,
            scrollable = false,
            editable = false,
            packageName = "com.android.settings",
        )

    private class FakeExecutor(var nodes: List<SnapshotNode>) : RecipeExecutor {
        val calls = mutableListOf<String>()
        var onSwipe: (() -> Unit)? = null

        override fun snapshot(): List<SnapshotNode> = nodes
        var failTaps = 0

        override fun tap(x: Int, y: Int): Boolean {
            calls.add("tap:$x,$y")
            if (failTaps > 0) {
                failTaps--
                return false
            }
            return true
        }
        override fun swipe(x1: Int, y1: Int, x2: Int, y2: Int, durationMs: Int): Boolean {
            calls.add("swipe")
            onSwipe?.invoke()
            return true
        }
        override fun keyevent(name: String): Boolean {
            calls.add("key:$name")
            return true
        }
        override fun sleep(ms: Long) = Unit
    }

    @Test
    fun `recipe json round trips`() {
        val recipe = DefaultRecipes.nightLight()
        val decoded = RecipeJson.decode(RecipeJson.encode(recipe))
        assertEquals(recipe, decoded)
        val list = RecipeJson.decodeList(RecipeJson.encodeList(listOf(recipe)))
        assertEquals(listOf(recipe), list)
    }

    @Test
    fun `recipe store persists user recipes over built-ins`() {
        val file = File(createTempDirectory().toFile(), "recipes.json")
        val store = RecipeStore(file)
        assertTrue(store.load().any { it.id == "night-light" })

        val custom = Recipe(
            id = "user-1",
            name = "My recipe",
            steps = listOf(RecipeStep(RecipeStep.Action.KEYEVENT, keycode = "HOME")),
        )
        store.add(custom)
        assertTrue(store.load().any { it.id == "user-1" })

        store.remove("user-1")
        assertFalse(store.load().any { it.id == "user-1" })
    }

    @Test
    fun `interpreter parses supported lines and reports the rest`() {
        val parsed = TaskInterpreter.interpret("open Display\nscroll down\nback\nнапиши привет")
        assertEquals(3, parsed.steps.size)
        assertEquals(RecipeStep.Action.TAP_TEXT, parsed.steps[0].action)
        assertEquals("Display", parsed.steps[0].target)
        assertEquals(RecipeStep.Action.SWIPE, parsed.steps[1].action)
        assertEquals(RecipeStep.Action.KEYEVENT, parsed.steps[2].action)
        assertEquals(listOf("напиши привет"), parsed.unsupported)
        assertNotNull(parsed.toRecipe())
    }

    @Test
    fun `interpreter understands russian commands`() {
        val parsed = TaskInterpreter.interpret("открой Настройки\nнажми Батарея\nдомой")
        assertEquals(3, parsed.steps.size)
        assertEquals("Настройки", parsed.steps[0].target)
        assertEquals(0, parsed.steps[1].maxScrolls)
        assertEquals("HOME", parsed.steps[2].keycode)
    }

    @Test
    fun `hazard classifier blocks destructive and payment labels`() {
        assertTrue(HazardClassifier.isHazardous("Delete account"))
        assertTrue(HazardClassifier.isHazardous("Pay now"))
        assertTrue(HazardClassifier.isHazardous("Удалить приложение"))
        assertTrue(HazardClassifier.isHazardous("Factory reset"))
        assertTrue(HazardClassifier.isHazardous("Send"))
        assertTrue(HazardClassifier.isHazardous("Send encrypted message"))
        assertTrue(HazardClassifier.isHazardous("Отправить сообщение"))
        assertFalse(HazardClassifier.isHazardous("Send feedback"))
        assertFalse(HazardClassifier.isHazardous("Отправитель"))
        assertFalse(HazardClassifier.isHazardous("Display and touch"))
        assertFalse(HazardClassifier.isHazardous(""))
    }

    @Test
    fun `runner taps an exact match`() {
        val executor = FakeExecutor(listOf(node("Display and touch", x = 540, y = 1200)))
        val result = RecipeRunner(executor).run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Display and touch")),
            ),
        )
        assertIs<RunResult.Completed>(result)
        assertEquals(listOf("tap:540,1200"), executor.calls)
    }

    @Test
    fun `runner scrolls until the target appears`() {
        val executor = FakeExecutor(listOf(node("Other button")))
        executor.onSwipe = { executor.nodes = listOf(node("Night Light", x = 10, y = 20)) }
        val result = RecipeRunner(executor).run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Night Light", maxScrolls = 2)),
            ),
        )
        assertIs<RunResult.Completed>(result)
        assertEquals(listOf("swipe", "tap:10,20"), executor.calls)
    }

    @Test
    fun `runner retries a rejected tap once`() {
        val executor = FakeExecutor(listOf(node("Settings", x = 10, y = 20)))
        executor.failTaps = 1
        val result = RecipeRunner(executor).run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Settings")),
            ),
        )
        assertIs<RunResult.Completed>(result)
        assertEquals(listOf("tap:10,20", "tap:10,20"), executor.calls)
    }

    @Test
    fun `runner blocks hazardous labels without tapping`() {
        val executor = FakeExecutor(listOf(node("Delete account")))
        val result = RecipeRunner(executor).run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Delete account")),
            ),
        )
        assertIs<RunResult.NeedsConfirmation>(result)
        assertEquals("Delete account", result.label)
        assertTrue(executor.calls.isEmpty())
    }

    @Test
    fun `runner fails when the target is missing`() {
        val executor = FakeExecutor(listOf(node("Something else")))
        val result = RecipeRunner(executor).run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.TAP_TEXT, target = "Nope", maxScrolls = 1)),
            ),
        )
        assertIs<RunResult.Failed>(result)
        assertEquals(0, result.failedStep)
    }

    @Test
    fun `runner honors cooperative cancel`() {
        val executor = FakeExecutor(listOf(node("Any")))
        var cancel = false
        val runner = RecipeRunner(executor, shouldStop = { cancel })
        cancel = true
        val result = runner.run(
            Recipe(
                id = "r",
                name = "r",
                steps = listOf(RecipeStep(RecipeStep.Action.SNAPSHOT)),
            ),
        )
        assertIs<RunResult.Failed>(result)
        assertEquals("stopped by user", result.summary)
    }

    @Test
    fun `audit log appends and reads entries newest first`() {
        val file = File(createTempDirectory().toFile(), "audit.jsonl")
        val log = AuditLog(file)
        log.append(AuditEntry(1, "r", "tap", "A", "ok"))
        log.append(AuditEntry(2, "r", "tap", "B", "failed"))
        val entries = log.entries()
        assertEquals(2, entries.size)
        assertEquals("B", entries[0].target)
        log.clear()
        assertTrue(log.entries().isEmpty())
    }
}
