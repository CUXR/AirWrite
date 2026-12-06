package com.example.airwrite

import android.view.View
import android.widget.TextView
import androidx.core.view.doOnPreDraw
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit

@RunWith(AndroidJUnit4::class)
class TranscriptDisplayTest {
    @Test
    fun snapshotsKeepRepeatedLettersAndOnlyCompareSequencesWithinTheSession() {
        val handler = TranscriptHandler()

        assertEquals("HELL", handler.accept(snapshot("first", 4, "HELL"))?.text)
        assertEquals("HELLO", handler.accept(snapshot("first", 5, "HELLO"))?.text)
        assertNull(handler.accept(snapshot("first", 4, "HE")))
        assertNull(handler.accept(snapshot("first", 5, "HEL")))
        assertEquals(true, handler.accept(snapshot("first", 6, "HELLO", committed = true))?.isCommitted)

        val nextSession = handler.accept(snapshot("second", 1, ""))
        assertEquals("", nextSession?.text)
        assertEquals(false, nextSession?.isCommitted)
    }

    @Test
    fun longerTranscriptWrapsWithoutEllipsisInBothEyeViews() {
        val phrase = "HELLO FROM AIRWRITE. THIS LONGER PHRASE SHOULD BE EASY TO READ IN BOTH LENSES."
        val result = CompletableFuture<List<Pair<Int, Boolean>>>()

        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                // Supersede the scheduled demo snapshots for the remainder of this activity.
                activity.onTranscriptMessage(snapshot("simulated", 100, phrase))
                val root = activity.window.decorView
                root.doOnPreDraw {
                    val matches = arrayListOf<View>()
                    root.findViewsWithText(matches, phrase, View.FIND_VIEWS_WITH_TEXT)
                    result.complete(
                        matches.filterIsInstance<TextView>().map { view ->
                            val layout = view.layout
                            layout.lineCount to (0 until layout.lineCount).any { line ->
                                layout.getEllipsisCount(line) > 0
                            }
                        },
                    )
                }
            }

            val eyeViews = result.get(5, TimeUnit.SECONDS)
            assertEquals(2, eyeViews.size)
            assertEquals(eyeViews[0], eyeViews[1])
            assertTrue(eyeViews.all { (lines, hasEllipsis) -> lines > 1 && !hasEllipsis })
        }
    }

    private fun snapshot(sessionId: String, seq: Long, text: String, committed: Boolean = false) =
        JSONObject()
            .put("type", if (committed) "transcript.commit" else "transcript.update")
            .put("session_id", sessionId)
            .put("seq", seq)
            .put("text", text)
            .put("is_final", committed)
            .put("timestamp_ms", 1_794_760_000_000L)
}
