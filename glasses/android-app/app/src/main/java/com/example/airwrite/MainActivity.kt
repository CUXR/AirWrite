package com.example.airwrite

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.View
import com.example.airwrite.databinding.ActivityMainBinding
import com.ffalcon.mercury.android.sdk.ui.activity.BaseMirrorActivity
import org.json.JSONObject

class MainActivity : BaseMirrorActivity<ActivityMainBinding>() {
    private val uiHandler = Handler(Looper.getMainLooper())
    private val transcript = TranscriptHandler()
    private val hideCommitStatus = Runnable { setCommitStatusVisible(false) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        startTranscriptDemo()
    }

    override fun onDestroy() {
        uiHandler.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    internal fun onTranscriptMessage(message: JSONObject) {
        val snapshot = transcript.accept(message) ?: return
        val displayText = snapshot.text.ifEmpty { getString(R.string.ready_to_write) }

        mBindingPair.updateView {
            transcriptText.text = displayText
        }

        uiHandler.removeCallbacks(hideCommitStatus)
        setCommitStatusVisible(snapshot.isCommitted)
        if (snapshot.isCommitted) {
            uiHandler.postDelayed(hideCommitStatus, COMMIT_STATUS_DURATION_MS)
        }
    }

    private fun setCommitStatusVisible(visible: Boolean) {
        mBindingPair.updateView {
            commitStatus.visibility = if (visible) View.VISIBLE else View.INVISIBLE
        }
    }

    private fun startTranscriptDemo() {
        val updates = listOf("H", "HE", "HEL", "HELL", "HELLO")
        updates.forEachIndexed { index, text ->
            uiHandler.postDelayed(
                { sendDemoSnapshot(index + 1L, text, isCommitted = false) },
                DEMO_START_DELAY_MS + index * DEMO_STEP_MS,
            )
        }
        uiHandler.postDelayed(
            { sendDemoSnapshot(updates.size + 1L, updates.last(), isCommitted = true) },
            DEMO_START_DELAY_MS + updates.size * DEMO_STEP_MS,
        )
    }

    private fun sendDemoSnapshot(sequence: Long, text: String, isCommitted: Boolean) {
        onTranscriptMessage(
            JSONObject()
                .put("type", if (isCommitted) TranscriptHandler.COMMIT else TranscriptHandler.UPDATE)
                .put("session_id", "simulated")
                .put("seq", sequence)
                .put("text", text)
                .put("is_final", isCommitted)
                .put("timestamp_ms", System.currentTimeMillis()),
        )
    }

    private companion object {
        const val DEMO_START_DELAY_MS = 1_500L
        const val DEMO_STEP_MS = 600L
        const val COMMIT_STATUS_DURATION_MS = 1_500L
    }
}
