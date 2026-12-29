package com.zhangzy.ferro_ling.bridge

import android.content.ComponentName
import android.content.Context
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CopyOnWriteArrayList

data class SessionInfo(
    val packageName: String,
    val title: String,
    val artist: String,
    val isPlaying: Boolean,
    val stateCode: Int,
    val positionMs: Long,
    val speed: Float,
    val updatedMs: Long,
)

/**
 * Self-contained MediaSession tracker and controller.
 * Designed with zero UI / third-party dependencies so it can be copied directly into ferro_flint later.
 */
object MediaSessionBridge {

    private val mainHandler = Handler(Looper.getMainLooper())
    private val trackedControllers = CopyOnWriteArrayList<Pair<MediaController, MediaController.Callback>>()
    private val uiListeners = CopyOnWriteArrayList<() -> Unit>()

    @Volatile
    private var appContext: Context? = null

    @Volatile
    private var started = false

    @Volatile
    var latestSessions: List<SessionInfo> = emptyList()
        private set

    private var sessionManager: MediaSessionManager? = null
    private var activeSessionsListener: MediaSessionManager.OnActiveSessionsChangedListener? = null

    fun isNotificationAccessGranted(context: Context): Boolean {
        val enabled = Settings.Secure.getString(
            context.contentResolver,
            "enabled_notification_listeners"
        ) ?: return false
        return enabled.contains(context.packageName)
    }

    fun addUiListener(listener: () -> Unit) {
        uiListeners.addIfAbsent(listener)
    }

    fun removeUiListener(listener: () -> Unit) {
        uiListeners.remove(listener)
    }

    fun notifyListenerStateChanged() {
        notifyUi()
    }

    fun onListenerDisconnected() {
        mainHandler.post {
            val mgr = sessionManager
            val listener = activeSessionsListener
            if (mgr != null && listener != null) {
                try {
                    mgr.removeOnActiveSessionsChangedListener(listener)
                } catch (_: Exception) {
                }
            }
            activeSessionsListener = null
            started = false
            notifyUi()
        }
    }

    fun ensureActiveSessionsBound() {
        val ctx = appContext ?: return
        if (!isNotificationAccessGranted(ctx)) return
        if (started && trackedControllers.isNotEmpty()) return
        mainHandler.post {
            attachSessionManager(ctx)
        }
    }

    fun ensureStarted(context: Context) {
        appContext = context.applicationContext
        LanBridgeServer.start(context.applicationContext)

        if (!isNotificationAccessGranted(context)) {
            latestSessions = emptyList()
            notifyUi()
            return
        }

        mainHandler.post {
            attachSessionManager(context.applicationContext)
        }
    }

    private fun attachSessionManager(context: Context) {
        val mgr = context.getSystemService(Context.MEDIA_SESSION_SERVICE) as? MediaSessionManager ?: return
        sessionManager = mgr
        val comp = ComponentName(context, FerroLingNotificationListener::class.java)

        if (!started) {
            val listener = MediaSessionManager.OnActiveSessionsChangedListener { controllers ->
                bindControllers(controllers ?: emptyList())
            }
            try {
                mgr.addOnActiveSessionsChangedListener(listener, comp, mainHandler)
                activeSessionsListener = listener
                started = true
            } catch (_: SecurityException) {
                started = false
                return
            }
        }

        try {
            val current = mgr.getActiveSessions(comp)
            bindControllers(current)
        } catch (_: SecurityException) {
            latestSessions = emptyList()
            notifyUi()
        }
    }

    private fun bindControllers(controllers: List<MediaController>) {
        // Unregister old callbacks
        for ((ctrl, cb) in trackedControllers) {
            try {
                ctrl.unregisterCallback(cb)
            } catch (_: Exception) {
            }
        }
        trackedControllers.clear()

        for (ctrl in controllers) {
            val cb = object : MediaController.Callback() {
                override fun onPlaybackStateChanged(state: PlaybackState?) {
                    rebuildAndBroadcast()
                }

                override fun onMetadataChanged(metadata: MediaMetadata?) {
                    rebuildAndBroadcast()
                }
            }
            try {
                ctrl.registerCallback(cb, mainHandler)
                trackedControllers.add(ctrl to cb)
            } catch (_: Exception) {
            }
        }

        rebuildAndBroadcast()
    }

    fun refreshSessionsSnapshot() {
        val rawList = mutableListOf<Pair<Int, SessionInfo>>()
        for ((ctrl, _) in trackedControllers) {
            val state = try {
                ctrl.playbackState
            } catch (_: Exception) {
                null
            } ?: continue
            val meta = try {
                ctrl.metadata
            } catch (_: Exception) {
                null
            }
            val title = meta?.getString(MediaMetadata.METADATA_KEY_TITLE)
                ?: meta?.description?.title?.toString()
                ?: ""
            val artist = meta?.getString(MediaMetadata.METADATA_KEY_ARTIST)
                ?: meta?.getString(MediaMetadata.METADATA_KEY_ALBUM_ARTIST)
                ?: meta?.description?.subtitle?.toString()
                ?: ""

            val stateCode = state.state
            val isPlaying = stateCode == PlaybackState.STATE_PLAYING
            val speed = if (state.playbackSpeed > 0f) state.playbackSpeed else 1.0f
            val info = SessionInfo(
                packageName = ctrl.packageName ?: "",
                title = title.trim(),
                artist = artist.trim(),
                isPlaying = isPlaying,
                stateCode = stateCode,
                positionMs = maxOf(0L, state.position),
                speed = speed,
                updatedMs = state.lastPositionUpdateTime,
            )

            var score = 0
            if (isPlaying) score += 10 else if (stateCode == PlaybackState.STATE_PAUSED) score += 3
            if (info.title.isNotEmpty()) score += 2
            rawList.add(score to info)
        }

        rawList.sortByDescending { it.first }
        val seen = HashSet<String>()
        val deduped = mutableListOf<SessionInfo>()
        for ((_, info) in rawList) {
            if (info.packageName.isNotEmpty() && seen.add(info.packageName)) {
                deduped.add(info)
            }
        }

        latestSessions = deduped
    }

    fun rebuildAndBroadcast() {
        refreshSessionsSnapshot()
        LanBridgeServer.broadcastSessionsJson(buildSessionsJson())
        notifyUi()
    }

    fun buildSessionsJson(): String {
        val root = JSONObject()
        root.put("type", "sessions")
        root.put("version", 1)
        root.put("device", Build.MODEL ?: "Android")
        root.put("uptime_ms", SystemClock.elapsedRealtime())

        val arr = JSONArray()
        for (s in latestSessions) {
            val obj = JSONObject()
            obj.put("package", s.packageName)
            obj.put("title", s.title)
            obj.put("artist", s.artist)
            obj.put("is_playing", s.isPlaying)
            obj.put("state_code", s.stateCode)
            obj.put("position_ms", s.positionMs)
            obj.put("speed", s.speed.toDouble())
            obj.put("updated_ms", s.updatedMs)
            arr.put(obj)
        }
        root.put("sessions", arr)
        return root.toString()
    }

    fun dispatchCommand(action: String, packageName: String, positionMs: Long): Boolean {
        val target = trackedControllers
            .map { it.first }
            .firstOrNull { packageName.isEmpty() || it.packageName == packageName }
            ?: trackedControllers.firstOrNull()?.first
            ?: return false

        val controls = target.transportControls
        return try {
            when (action.lowercase()) {
                "play" -> controls.play()
                "pause" -> controls.pause()
                "seek" -> controls.seekTo(maxOf(0L, positionMs))
                "next" -> controls.skipToNext()
                "previous" -> controls.skipToPrevious()
                else -> return false
            }
            mainHandler.postDelayed({ rebuildAndBroadcast() }, 180)
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun notifyUi() {
        mainHandler.post {
            for (l in uiListeners) {
                try {
                    l()
                } catch (_: Exception) {
                }
            }
        }
    }
}
