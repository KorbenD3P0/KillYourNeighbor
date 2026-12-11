package com.dienamicengine.killyourneighbor

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.core.app.NotificationManagerCompat
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

/** Phone notifications through Firebase. Every call is safe when Firebase is not set up: it just reports "unavailable". */
object Push {
    const val CHANNEL = "turns"

    /** True when this build carries the owner's Firebase config. Without it the app still works but cannot be notified. */
    fun available(context: Context): Boolean = FirebaseApp.getApps(context).isNotEmpty()

    /** The turn channel must exist before a notification arrives, or Android drops it. */
    fun createChannel(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(CHANNEL, "Your turn", NotificationManager.IMPORTANCE_DEFAULT).apply {
            description = "A nudge when it becomes your turn in a take-your-time game"
        }
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    /** Android 13+ asks the person for permission; earlier versions only let them switch notifications off in settings. */
    fun needsPermissionRequest(context: Context): Boolean =
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED

    fun allowed(context: Context): Boolean = !needsPermissionRequest(context) && NotificationManagerCompat.from(context).areNotificationsEnabled()

    /** This phone's Firebase token, or null if Firebase is not set up or cannot be reached. */
    suspend fun token(context: Context): String? {
        if (!available(context)) return null
        return suspendCancellableCoroutine { cont ->
            try {
                FirebaseMessaging.getInstance().token.addOnCompleteListener { t ->
                    if (cont.isActive) cont.resume(if (t.isSuccessful) t.result else null)
                }
            } catch (e: Exception) { if (cont.isActive) cont.resume(null) }
        }
    }
}

/**
 * Receives Firebase's callbacks. A turn notification that arrives while the app is closed is drawn by Android itself from the server's
 * message (that is what the "turns" channel is for); one that arrives while the app is open is deliberately not shown. A new token means
 * the games must be registered again, which the app does the next time it opens its list.
 */
class KynMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        PushBook(object : KeyValue {
            private val prefs = getSharedPreferences("kyn", MODE_PRIVATE)
            override fun get(key: String) = prefs.getString(key, null)
            override fun put(key: String, value: String?) { prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply() }
        }).clearRegistered()
    }
}
