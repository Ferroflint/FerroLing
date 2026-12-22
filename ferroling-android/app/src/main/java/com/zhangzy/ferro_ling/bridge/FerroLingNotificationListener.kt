package com.zhangzy.ferro_ling.bridge

import android.service.notification.NotificationListenerService

/**
 * Minimal NotificationListenerService required by Android to access MediaSessionManager.
 * No notification contents are read or stored.
 */
class FerroLingNotificationListener : NotificationListenerService() {

    override fun onListenerConnected() {
        super.onListenerConnected()
        MediaSessionBridge.ensureStarted(applicationContext)
    }

    override fun onListenerDisconnected() {
        super.onListenerDisconnected()
        MediaSessionBridge.notifyListenerStateChanged()
    }
}
