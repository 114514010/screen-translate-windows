# stlxw — 识屏翻译宿主（Windows 端）

屏幕上的英文，原位盖成中文。宿主只管插件、审计、自更新；翻译和识屏都是插件。
英→中单向；OCR 用 Windows 自带的 `Windows.Media.Ocr`（离线、不用装模型、不联网）。

## 装

1. 装 Python 3.10+（勾选 Add to PATH）。
2. 解压 zip，双击 `run.bat`。首次会自动建虚拟环境并装 `Pillow`、`winsdk`、`dxcam`。
3. 想离线翻译就再装本地模型（约 100MB）：

```bat
.venv\Scripts\python.exe -m pip install argostranslate
.venv\Scripts\python.exe tools\install-mt.py
.venv\Scripts\python.exe -m stlxw doctor
```

术语表不进本仓库：构建/发布前 `tools/sync-spec.py` 从 `screen-translate-spec` 拉取并校验 sha256。

## 用

```bat
run.bat                       :: 识屏翻译
run.bat serve                 :: 只当翻译服务（127.0.0.1:8733，给别的端用）
run.bat terms --add "agent => 智能体 | 代理商"
run.bat update                :: 立刻检查更新
run.bat rollback              :: 新版有问题就退回上一版
```

- **热键**：全局 `Ctrl+G`、`F8` 开关键（RegisterHotKey，不抢焦点、不要管理员）。被占用时退回控制台回车。
- **显示**：A 方案原位覆盖——译文贴在原文那一行，鼠标穿透，不挡你点东西。
- **滚动**：逐帧重抓重排，跟着画面走；内容滚到顶就把覆盖层关掉（`--keep-at-top` 可改成留在顶部）。
- **更新**：每次启动先问 GitHub 有没有新版，有就下载、校验 sha256、解到 `versions/<版本>` 再切 `current.txt`，失败自动保持旧版。

## 插件

外部插件放 `%LOCALAPPDATA%\stlx\plugins\<id>\plugin.json`，字段见 `spec/schema/plugin.schema.json`。
能力：`translate` / `ocr` / `overlay`；`hostApi` 主版本必须与宿主一致。

## 结构

| 路径 | 作用 |
| --- | --- |
| `stlxw/host.py` | 插件注册、能力表、配置、HTTP |
| `stlxw/updater.py` | 自更新：release 查询、semver、sha256、zip 安全解包、切换/回滚 |
| `stlxw/capture_win.py` | 抓屏：DXGI（dxcam）优先，回落 GDI |
| `stlxw/ocr_win.py` | 系统 OCR：`Windows.Media.Ocr`，要 en-US 即可 |
| `stlxw/overlay_win.py` | 原位覆盖：置顶、鼠标穿透、不抢焦点 |
| `stlxw/hotkey_win.py` | `RegisterHotKey` 全局热键 |
| `stlxw/plugins/translate.py` | 翻译插件：服务→本地模型→仅术语 + 术语约束翻译 |

## 测

```bat
set SPEC_DIR=..\screen-translate-spec
.venv\Scripts\python.exe -m pytest tests -q
```

跨平台逻辑（术语、更新、服务、流水线）在本机就能跑；`tests/test_win_runtime.py`
是 Windows 专属验收（系统 OCR / 抓屏 / 覆盖层 / 整程序起停），只在 Windows 上执行。

## 已知限制

- 高分屏（缩放 125%/150%）下 OCR 框按物理像素对齐，覆盖层也按物理像素定位，正常；但混合 DPI 的多显示器未适配。
- 系统 OCR 只认「装了语言包的语言」；本工具只需要 en-US。
- 只做英→中，不做中→英。
