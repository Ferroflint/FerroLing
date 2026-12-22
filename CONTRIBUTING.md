# 协作开发指南 (Contributing)

欢迎参与 **YT Float Sub & 飞灵小灵 (FerroLing)** 的开发！

## 1. 环境准备

### 桌面端（Python 3.10+）
```bash
git clone https://github.com/Ferroflint/FerroLing.git
cd FerroLing
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

### 安卓端（可选，仅修改 `ferroling-android/` 时需要）
- JDK 17+（推荐 JDK 21）
- Android SDK（`compileSdk = 36`）
- 新建 `ferroling-android/local.properties`（已被 `.gitignore` 忽略），填入本机 `sdk.dir=...`

---

## 2. 本地运行与测试

```bash
# 运行全部单元测试（提交前务必保证通过）
PYTHONPATH=src python -m unittest discover -s tests -v

# 启动桌面端
PYTHONPATH=src python -m yt_float_sub.main
```

---

## 3. Git 协作流程（推荐）

1. **不要直接往 `main` 分支强推**，每个新功能或修复新建一个分支：
   ```bash
   git checkout main
   git pull origin main
   git checkout -b feat/vocab-library   # 新功能用 feat/xxx，修 bug 用 fix/xxx
   ```
2. 开发完成并跑通单元测试后提交：
   ```bash
   git add .
   git commit -m "feat: add personal English vocabulary library"
   git push -u origin feat/vocab-library
   ```
3. 在 GitHub 上发起 **Pull Request (PR)** 合并到 `main`，互相 Review 后点击 Merge。

---

## 4. 注意事项

- `config.json`、`dist/`、`ferroling-android/local.properties` 等本地文件已在 `.gitignore` 中忽略，请勿提交个人代理地址、本机绝对路径或大体积二进制包。
- 安卓端桥接层 `com.zhangzy.ferro_ling.bridge` 请保持**零第三方依赖**，以便未来无痛并入 `ferro_flint` 主工程。
