package com.zhangzy.ferro_ling

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.zhangzy.ferro_ling.bridge.BridgeForegroundService
import com.zhangzy.ferro_ling.bridge.LanBridgeServer
import com.zhangzy.ferro_ling.bridge.MediaSessionBridge

class MainActivity : Activity() {

    private lateinit var permBadge: TextView
    private lateinit var permDetail: TextView
    private lateinit var lanStatusText: TextView
    private lateinit var sessionsText: TextView

    private val uiRefreshCallback: () -> Unit = { refreshUi() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildContentView())

        BridgeForegroundService.start(this)
        MediaSessionBridge.ensureStarted(this)
    }

    override fun onResume() {
        super.onResume()
        MediaSessionBridge.addUiListener(uiRefreshCallback)
        MediaSessionBridge.ensureStarted(this)
        refreshUi()
    }

    override fun onPause() {
        super.onPause()
        MediaSessionBridge.removeUiListener(uiRefreshCallback)
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun cardBackground(fillColor: Int = Color.parseColor("#171D28")): GradientDrawable {
        return GradientDrawable().apply {
            setColor(fillColor)
            cornerRadius = dp(14).toFloat()
            setStroke(dp(1), Color.parseColor("#252E3E"))
        }
    }

    private fun buildContentView(): ScrollView {
        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#0E1219"))
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(42), dp(20), dp(28))
        }
        scroll.addView(root)

        // Header
        val title = TextView(this).apply {
            text = "飞灵小灵 · FerroLing"
            textSize = 22f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }
        val subtitle = TextView(this).apply {
            text = "免 USB 调试 · 局域网实时同步字幕与播放控制"
            textSize = 13f
            setTextColor(Color.parseColor("#8B98B0"))
            setPadding(0, dp(4), 0, dp(18))
        }
        root.addView(title)
        root.addView(subtitle)

        // Card 1: Notification Access
        val permCard = makeCard().apply {
            val h = makeCardTitle("1. 通知使用权（读取播放器必备）")
            addView(h)

            permBadge = TextView(this@MainActivity).apply {
                textSize = 15f
                setTypeface(null, Typeface.BOLD)
                setPadding(0, dp(6), 0, dp(4))
            }
            addView(permBadge)

            permDetail = TextView(this@MainActivity).apply {
                textSize = 12f
                setTextColor(Color.parseColor("#8B98B0"))
                setPadding(0, 0, 0, dp(12))
            }
            addView(permDetail)

            val btnPerm = makePrimaryButton("去开启「通知使用权」") {
                startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }
            addView(btnPerm)
        }
        root.addView(permCard)

        // Card 2: LAN Bridge Status
        val lanCard = makeCard().apply {
            addView(makeCardTitle("2. 局域网无线连接状态"))
            lanStatusText = TextView(this@MainActivity).apply {
                textSize = 14f
                setTextColor(Color.parseColor("#DCE5F4"))
                setPadding(0, dp(8), 0, dp(8))
                setLineSpacing(dp(4).toFloat(), 1f)
            }
            addView(lanStatusText)

            val btnRefresh = makeSecondaryButton("刷新状态") {
                MediaSessionBridge.ensureStarted(this@MainActivity)
                refreshUi()
            }
            addView(btnRefresh)
        }
        root.addView(lanCard)

        // Card 3: Active Media Sessions
        val sessCard = makeCard().apply {
            addView(makeCardTitle("3. 当前检测到的播放器"))
            sessionsText = TextView(this@MainActivity).apply {
                textSize = 13f
                setTextColor(Color.parseColor("#CBD5E1"))
                setPadding(0, dp(8), 0, 0)
                setLineSpacing(dp(5).toFloat(), 1f)
            }
            addView(sessionsText)
        }
        root.addView(sessCard)

        return scroll
    }

    private fun makeCard(): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = cardBackground()
            setPadding(dp(16), dp(14), dp(16), dp(14))
            val lp = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
            lp.bottomMargin = dp(14)
            layoutParams = lp
        }
    }

    private fun makeCardTitle(text: String): TextView {
        return TextView(this).apply {
            this.text = text
            textSize = 14f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.parseColor("#93C5FD"))
        }
    }

    private fun makePrimaryButton(label: String, onClick: () -> Unit): Button {
        return Button(this).apply {
            text = label
            setTextColor(Color.WHITE)
            textSize = 13f
            isAllCaps = false
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#3B82F6"))
                cornerRadius = dp(10).toFloat()
            }
            setPadding(dp(14), dp(10), dp(14), dp(10))
            setOnClickListener { onClick() }
        }
    }

    private fun makeSecondaryButton(label: String, onClick: () -> Unit): Button {
        return Button(this).apply {
            text = label
            setTextColor(Color.parseColor("#E2E8F0"))
            textSize = 13f
            isAllCaps = false
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#222B3B"))
                cornerRadius = dp(10).toFloat()
                setStroke(dp(1), Color.parseColor("#334155"))
            }
            setPadding(dp(14), dp(8), dp(14), dp(8))
            setOnClickListener { onClick() }
        }
    }

    private fun refreshUi() {
        val granted = MediaSessionBridge.isNotificationAccessGranted(this)
        if (granted) {
            permBadge.text = "● 已开启通知使用权"
            permBadge.setTextColor(Color.parseColor("#22C55E"))
            permDetail.text = "已可实时监听 YouTube、网易云音乐、Spotify 并支持精准跳转播放。"
        } else {
            permBadge.text = "● 尚未开启通知使用权"
            permBadge.setTextColor(Color.parseColor("#EF4444"))
            permDetail.text = "请点击下方按钮，在列表中找到「飞灵小灵」并打开开关。"
        }

        val ip = LanBridgeServer.getLocalIpv4()
        val count = LanBridgeServer.connectedClientCount
        val connStr = if (count > 0) "已连接 $count 台电脑" else "等待电脑端自动发现（同一 Wi-Fi 下自动连接）"
        lanStatusText.text = "本机地址：$ip:${LanBridgeServer.TCP_PORT}\n连接状态：$connStr"

        val list = MediaSessionBridge.latestSessions
        if (list.isEmpty()) {
            sessionsText.text = "暂无活跃播放器（请打开 YouTube / 网易云 / Spotify 播放任意内容）"
        } else {
            val sb = StringBuilder()
            for (s in list) {
                val icon = if (s.isPlaying) "▶" else "⏸"
                val sec = s.positionMs / 1000
                val ts = String.format("%02d:%02d", sec / 60, sec % 60)
                sb.append("$icon ${s.title.ifEmpty { s.packageName }}\n")
                sb.append("   ${s.artist.ifEmpty { s.packageName }}  ·  $ts\n\n")
            }
            sessionsText.text = sb.toString().trim()
        }
    }
}
