# 飞灵小灵（FerroLing）模块规范与融合说明

## 1. 模块定位与命名规范

* **中文名**：飞灵小灵
* **英文名**：FerroLing
* **Android 包名**：`com.zhangzy.ferro_ling`（与飞灵主工程 `com.zhangzy.ferro_flint` 保持同一命名空间体系）
* **独立孵化路径**：`yt-float-sub/ferroling-android/`
* **核心职责**：无需 Root、无需 USB/无线调试，仅通过系统「通知使用权」（`NotificationListenerService`）实时采集手机上所有活跃播放器的媒体会话状态，并通过局域网向桌面端推送状态及执行原生 `seekTo / play / pause` 控制。

---

## 2. 零依赖可插拔架构（面向未来无痛并入 `ferro_flint`）

安卓端核心逻辑全部收敛在 `com.zhangzy.ferro_ling.bridge` 包下，**不依赖任何第三方库、不依赖 UI 层**：

```text
com.zhangzy.ferro_ling.bridge/
├── FerroLingNotificationListener.kt   # NotificationListenerService 入口
├── MediaSessionBridge.kt              # MediaSessionManager 监听 + transportControls(seekTo/play/pause)
├── LanBridgeServer.kt                 # TCP 48765 (NDJSON) + UDP 48766 局域网自动发现广播
└── BridgeForegroundService.kt         # 轻量前台保活服务
```

### 未来并入 `ferro_flint` 的迁移步骤
1. 将 `com.zhangzy.ferro_ling.bridge` 下的 4 个 Kotlin 文件直接复制到 `ferro_flint/android/app/src/main/kotlin/com/zhangzy/ferro_flint/bridge/`（仅需修改首行 `package`）。
2. 在 `ferro_flint/android/app/src/main/AndroidManifest.xml` 中注册 `FerroLingNotificationListener` 和 `BridgeForegroundService` 及权限（`INTERNET`、`ACCESS_WIFI_STATE`、`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`）。
3. 飞灵桌面端（Flutter）可直接复用 `dart:io` 的 `Socket` + `RawDatagramSocket` 对接同一套 FerroLing Protocol v1。

---

## 3. FerroLing Protocol v1（局域网通信协议）

### 3.1 UDP 自动发现（端口 `48766`）
手机端每 2 秒向局域网广播：
```json
{
  "type": "ferroling_beacon",
  "version": 1,
  "device": "PLZ110",
  "port": 48765
}
```

### 3.2 TCP 长连接（端口 `48765`，NDJSON 每行一条 JSON）

**手机 → 电脑（会话状态推送，状态变更实时推送 + 每 1.5s 心跳）：**
```json
{
  "type": "sessions",
  "device": "PLZ110",
  "uptime_ms": 125731508,
  "sessions": [
    {
      "package": "com.netease.cloudmusic",
      "title": "Yeh Yeh",
      "artist": "Diana Krall/Georgie Fame",
      "is_playing": true,
      "state_code": 3,
      "position_ms": 119460,
      "speed": 1.0,
      "updated_ms": 125730000
    }
  ]
}
```

**电脑 → 手机（精准控制指令）：**
```json
{"type": "command", "action": "seek", "package": "com.netease.cloudmusic", "position_ms": 98000}
{"type": "command", "action": "play", "package": "com.google.android.youtube"}
{"type": "command", "action": "pause", "package": "com.spotify.music"}
```

---

## 4. 后续功能演进规划：英语词汇与语料学习库

计划在桌面端与未来飞灵主程序中增加 **个人英语学习库（Vocab & Clipping Vault）**：

* **一键收藏入口**：
  * 悬浮字幕窗：单击/收藏英文单词或长按收藏整句（自动带上中文翻译、当前时间点、所属视频/歌曲名与来源 App）。
  * 全文字幕（时间轴/文章模式）：支持标记精彩句段加入学习库。
* **本地优先存储格式（JSON / SQLite，可导出 Markdown 无缝导入飞灵笔记）**：
  ```json
  {
    "id": "uuid",
    "term": "neuroplasticity",
    "sentence_en": "Neuroplasticity is the brain's ability to change in response to experience.",
    "sentence_zh": "神经可塑性是大脑响应经验而改变的能力。",
    "source_app": "youtube",
    "source_title": "Change Your Brain: Neuroscientist Dr. Andrew Huberman",
    "source_id": "SwQhKFMxmDY",
    "timestamp_ms": 2964190,
    "created_at": "2026-12-22T11:05:00+08:00",
    "review_count": 0
  }
  ```
* **与飞灵（FerroFlint）融合**：支持一键同步到飞灵本地优先笔记/复习待办，形成「听播客/听歌 → 实时双语理解 → 标记词句 → 飞灵知识库沉淀与复习」的完整闭环。
