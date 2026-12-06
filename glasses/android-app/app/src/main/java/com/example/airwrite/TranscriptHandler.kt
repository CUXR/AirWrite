package com.example.airwrite

import org.json.JSONObject

internal class TranscriptHandler {
    private var latest: Snapshot? = null

    fun accept(message: JSONObject): Snapshot? {
        val sessionId = (message.opt("session_id") as? String)?.takeIf { it.isNotBlank() }
            ?: return null
        val sequence = when (val value = message.opt("seq")) {
            is Int -> value.toLong()
            is Long -> value
            else -> return null
        }
        val text = message.opt("text") as? String ?: return null
        val isCommitted = when (message.opt("type")) {
            UPDATE -> false
            COMMIT -> true
            else -> return null
        }
        if (message.opt("is_final") != isCommitted) return null

        val previous = latest
        if (previous?.sessionId == sessionId && sequence <= previous.sequence) return null

        return Snapshot(sessionId, sequence, text, isCommitted).also { latest = it }
    }

    data class Snapshot(
        val sessionId: String,
        val sequence: Long,
        val text: String,
        val isCommitted: Boolean,
    )

    companion object {
        const val UPDATE = "transcript.update"
        const val COMMIT = "transcript.commit"
    }
}
