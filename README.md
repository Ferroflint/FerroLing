# YT Float Sub & 飞灵小灵 (FerroLing)

在 **安卓手机** 上使用 **YouTube 官方 App / 网易云音乐 / Spotify** 播放视频或音乐时，将播放状态与时间轴实时同步到 **Windows 电脑**，呈现极简纯文字双语悬浮字幕、沉浸式专注字幕流与播客文章双语阅读视图。

## 核心特性

- **双连接模式（免 USB 调试优先 + ADB 备用）**：
  - **飞灵小灵 (FerroLing) Wi-Fi 直连**：安装极简安卓伴侣端（`com.zhangzy.ferro_ling`，仅 ~850 KB），开启「通知使用权」即可脱离数据线与开发者选项，支持局域网 UDP 广播 + 并发 TCP 端口自动发现。
  - **ADB 模式（免装手机端）**：支持 USB / 无线 ADB 读取 `dumpsys media_session`。
- **多播放源自动识别与标签栏切换**：
  - 支持 **YouTube**、**网易云音乐**、**Spotify**，顶栏横向胶囊标签一键切换后台播放源并精准控制播放/暂停。
  - 在飞灵小灵模式下，支持 **全平台点击字幕/歌词原生 `seekTo` 无感跳转播放**。
- **三视图现代桌面端**：
  - **专注字幕**：居中沉浸式字幕流，滚轮自由浏览，点击任意一句跳转播放。
  - **全文字幕**：支持 **时间轴模式** 与 **文章模式（去时间轴、自动合并自然段落，专为 Podcast 优化）**，支持关键词搜索、一键批量全文翻译、复制全文与 Windows 原生弹窗导出 TXT。
  - **偏好设置**：主/副字幕取色器与配色预设、字体/字号、行间距、中英间距、文字/背景透明度、文字描边、单实例保护与固定用户目录持久化（`%APPDATA%\YTFloatSub\config.json`）。
- **纯文字悬浮字幕交互**：
  - 左键拖动位置 · 左键长按复制整句 · 左键单击单词复制 · 滚轮调字号 · 鼠标中键开关翻译 · 右键切换手机播放/暂停。

---

## 快速开始（Windows 桌面端）

### 方式一：直接运行源码

```powershell
git clone https://github.com/Ferroflint/FerroLing.git
cd FerroLing
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
set PYTHONPATH=src
python -m yt_float_sub.main
```

或直接双击根目录的 **`run.bat`**。

### 方式二：打包为 Windows 单文件 EXE

双击根目录的 **`build_exe.bat`**，将在 `dist\YTFloatSub.exe` 生成无需 Python 环境的单文件可执行程序。

---

## 编译安卓伴侣端：飞灵小灵 (`com.zhangzy.ferro_ling`)

1. 在 `ferroling-android/local.properties` 中配置本机 Android SDK 路径：
   ```properties
   sdk.dir=你的Android_SDK路径
   ```
2. 执行构建：
   ```bash
   cd ferroling-android
   ./gradlew assembleDebug
   ```
   输出 APK：`ferroling-android/app/build/outputs/apk/debug/app-debug.apk`

详细通信协议、模块解耦说明与后续英语词汇库规划见 [docs/FERROLING_BRIDGE_SPEC.md](docs/FERROLING_BRIDGE_SPEC.md)。

---

## 项目结构

```text
yt-float-sub/
├── launcher.py                   # PyInstaller 打包入口
├── run.bat                       # Windows 一键启动脚本
├── build_exe.bat                 # Windows 单文件 EXE 打包脚本
├── docs/
│   └── FERROLING_BRIDGE_SPEC.md  # 飞灵小灵协议规范、模块融合指南与词汇库规划
├── ferroling-android/            # 飞灵小灵安卓伴侣工程 (com.zhangzy.ferro_ling)
├── src/yt_float_sub/
│   ├── main.py                   # 主程序入口、单实例锁与多线程调度
│   ├── control_panel.py          # 三视图主窗口（专注字幕主页 + 顶栏播放源标签）
│   ├── transcript_view.py        # 全文字幕页（时间轴 / 播客文章模式 / 搜索 / 导出）
│   ├── settings_view.py          # 独立偏好设置页（配色、间距、透明度、网络与设备）
│   ├── overlay_ui.py             # 纯文字悬浮字幕窗
│   ├── ferroling_client.py       # 飞灵小灵局域网发现 + TCP NDJSON 客户端
│   ├── adb_monitor.py            # ADB MediaSession 采集与远程控制
│   ├── youtube_subs.py           # YouTube 视频匹配、字幕拉取与批量翻译
│   ├── music_lyrics.py           # 网易云音乐 & LRCLIB 双语歌词拉取与 LRC 解析
│   ├── sync_engine.py            # 二分查找同步引擎与文章段落合并算法
│   ├── file_dialog.py            # Windows 原生文件保存/打开对话框封装
│   └── config.py                 # 跨版本用户目录配置持久化
└── tests/
    └── test_core.py              # 核心单元测试
```

## 运行测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## 参与协作

欢迎一起开发！协作流程、分支规范与环境搭建请查看 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

本项目采用 [Apache License 2.0](LICENSE) 开源协议。
