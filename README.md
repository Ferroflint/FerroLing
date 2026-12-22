# yt-float-sub

在 **安卓手机使用 YouTube 官方 App** 播放视频时，通过 ADB 实时读取播放进度，在 **Windows 电脑** 上显示**可自由拖动位置、调整大小的双语悬浮字幕**。

## 核心特性

- **精美暗色系主控面板 + 系统托盘**：
  - 顶部与设备卡片实时展示 **连接状态胶囊徽章**（绿点：已连接并显示手机型号与 USB/无线模式；黄点：等待手机授权；红点：未检测到设备）。
  - 一键 **刷新检测**、**无线 ADB 连接**、**显示/隐藏悬浮字幕**、**重置悬浮窗位置**。
  - 可视化滑块实时调节字号与背景透明度，内置主/副字幕语言选择、HTTP 代理配置与 `adb.exe` 文件浏览选择。
  - 关闭主控面板自动最小化到系统托盘，不打断悬浮字幕显示。
- **支持 YouTube 官方 App**：通过 `adb shell dumpsys media_session` 读取手机端播放状态、倍速与毫秒级进度，手机端无需安装任何额外软件。
- **可自由调整大小和位置的悬浮窗**：
  - 鼠标左键按住窗口任意处即可**拖动位置**，拖拽四条边或四个角即可 **8 方向自由调整大小**。
  - 顶部工具栏带有实时连接状态圆点，鼠标移开自动隐藏，仅保留半透明圆角字幕区域。
  - 支持 `Ctrl + 滚轮` 实时调字号、`Alt + 滚轮` 实时调背景透明度，并自动保存配置到 `config.json`。
- **原版精准字幕 + 双语显示**：自动匹配当前视频并拉取 YouTube 原生字幕（默认原语种 + 简体中文双语），支持粘贴 YouTube 链接覆盖与 ±0.5s 时间轴微调。

---

## Windows 快速开始

### 1. 准备环境

1. 安装 **Python 3.10+**（安装时勾选 `Add Python to PATH`）。
2. 安装 **ADB (Android Platform-Tools)**：
   - 下载 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) 并解压，将 `adb.exe` 所在目录加入系统 `PATH`（或在程序右键菜单里直接指定 `adb.exe` 的完整路径）。
3. 安卓手机开启 **开发者选项 → USB 调试**，用数据线连接电脑并在手机上点击「允许 USB 调试」。
   - **想无线使用？** 先插线运行 `adb tcpip 5555`，再运行 `adb connect <手机局域网IP>:5555`，即可拔掉数据线。

### 2. 启动程序

双击项目根目录的 **`run.bat`**（首次运行会自动创建 `.venv` 并安装依赖），或者在终端手动运行：

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
set PYTHONPATH=src
python -m yt_float_sub.main
```

### 3. 常用操作

| 操作 | 说明 |
| --- | --- |
| 左键拖动悬浮窗 | 调整字幕位置 |
| 拖拽四边 / 四角 | 调整悬浮窗大小 |
| `Ctrl + 鼠标滚轮` | 实时放大 / 缩小字号 |
| `Alt + 鼠标滚轮` | 实时调整背景透明度 |
| 悬停顶部 `-0.5s` / `+0.5s` | 微调字幕提前或延后 |
| 悬停顶部 `链接` 或右键菜单 | 当自动匹配有偏差时，手动粘贴 YouTube 链接/ID |
| 悬停顶部 `锁定` | 锁定窗口位置与大小，防止误拖 |
| 右键菜单 → 设置代理 | 配置代理（例如 `http://127.0.0.1:7890`） |

---

## 项目结构

```text
yt-float-sub/
├── run.bat                       # Windows 一键启动脚本
├── requirements.txt              # Python 依赖
├── pyproject.toml                # 项目配置
├── src/yt_float_sub/
│   ├── main.py                   # 主程序入口与后台线程调度
│   ├── adb_monitor.py            # ADB MediaSession 轮询与进度平滑插值
│   ├── youtube_subs.py           # YouTube 视频自动匹配与双语字幕拉取
│   ├── sync_engine.py            # 二分查找字幕时间轴同步引擎
│   ├── overlay_ui.py             # PySide6 可拖拽缩放半透明悬浮字幕窗
│   └── config.py                 # 本地 config.json 配置持久化
└── tests/
    └── test_core.py              # 核心解析与同步单元测试
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
