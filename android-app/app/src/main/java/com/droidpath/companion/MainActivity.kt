package com.droidpath.companion

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            CompanionScreen(onSelfCheck = ::runSelfCheck)
        }
    }

    /** Runs the bundled-asset self-check against the app AssetManager. */
    private fun runSelfCheck(): SelfCheckResult =
        SelfCheck.run { name ->
            runCatching { assets.open(name).use { stream -> stream.readBytes() } }.isSuccess
        }
}
