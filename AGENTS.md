# AGENTS.md

给在本仓库里干活的 AI 代理 / 协作者的约定。改代码前先读 `docs/handoff.md`（架构与交接），
再读 `docs/superpowers/` 下的 spec / plan。

## 通用

- 语言：代码注释、文档、提交信息一律用**中文**。
- 分层：`tools_cli`（素材 / 打包）→ `pet`（核心）→ `modules`（功能）→ `ui`（界面）。
  功能模块必须实现 `enable/tick/disable`，由 `main.py` 统一驱动。
- 不要过度设计：只做被要求的改动，不顺手重构、不预置用不上的抽象。
- **新增文字气泡（Toast）必须先征得用户同意**：不能随新功能擅自添加，也不默认加
  “成功提示 / 缺币提示 / 状态提示”等气泡；可以提议，但只有用户明确同意后才能加。
  用户明确要求保留的现有气泡不受影响。

## 本机环境注意

- **PowerShell 5 不支持 heredoc（`<<`）与 `&&`**。多行提交信息先写到临时文件再用 `git commit -F <file>`；
  串联命令用 `;`。
- **`RunCommand` 每条命令都是新 shell，环境变量不跨命令保留**。需要 PAT 时，
  把「`git credential fill` 取 token + 调用 API」写在**同一条命令**里。
- **无 `gh` CLI**，发布用 `curl.exe`（`C:\WINDOWS\system32\curl.exe`）+ GitHub REST API。
- **本机装了实时杀软（腾讯电脑管家）**：会短暂持有刚写出的 exe / dll 句柄，
  对这些文件改名 / 搬移 / 删除可能偶发 `WinError 5 拒绝访问`。**先重试**，不要当逻辑 bug。
- 装包走内网代理：
  `python -m pip install --proxy http://127.0.0.1:8888 --index-url https://pypi.org/simple <pkg>`
- **在编辑器里打开着的文件可能被独占**：此时改文件会只落在编辑器缓冲里（工具层报成功、**磁盘没变**），
  写盘直接改还会吃 `WinError 32`。改完关键文件（尤其 `assets/*.json`、`*.csv`）后用 shell 复读一次校验；
  被占住就请用户关掉那个程序（本机在 `assets/assign.csv` 上踩过）。

## 测试

- 全量：`python -m pytest -q -p no:cacheprovider`（1.0.1 共 **524** 个用例）。
- 本机 **不打印 `N passed` 汇总行**，判断全绿看**退出码是否为 0**；
  用例数用 `--collect-only -q -p no:cacheprovider` 逐文件求和交叉确认。
- 加 `-p no:cacheprovider` 避免在仓库留下 `.pytest_cache`。
- 改了行为 / 菜单 / 素材管线就要同步补测试，不要只改实现。

## 素材管线

- **素材自带 alpha 就走透明轨，没去背的自动落卡片轨**：`process_gif()` 按首帧 alpha 判定，
  没 alpha 不再算失败（`prepare.py` 退出码保持 0），而是记成 `card` 轨，
  渲染层给它套一层圆角卡片把不透明背景框起来（`pet/sprite.render_frame`）。
- 去背实现（`sample_background` / `remove_background` / `analyze_frame` / `grade` 等）保留在
  `tools_cli/gif_pipeline.py` 且有单测，但**已无调用方**；`--tol` / `--edge-min` 保留但不再生效。
- 命名必须 `lulu_xxx.gif`；同图按 md5 去重；**删图后必须跑 `python tools_cli/assign.py --prune`**
  清掉 `categories.json` 与 `.index.json` 里的悬空引用（不清理 `.index.json` 会让同一张图重放时被去重跳过）。
- **分类与循环打标走 `tools_cli/assign.py`**：清单是 CSV `file,category,loop,enable`，可一张图写多行归多类；
  清单里点名的素材先摘出原分类再归位，没点名的不动。**不要在 `categories.json` 里手工挪文件名**。
- **是否可循环是素材属性**：`categories.json` 的 `loops`（文件名 → bool）决定素材循环还是只播一次，
  缺省视为可循环。`Sprite.play()` 只认素材属性，**不提供「强制播一次」的调用入口**；
  改循环行为要改素材属性，不要在调用方加特判。
- **是否启用也是素材属性**：`categories.json` 的 `enabled`（文件名 → bool，缺省视为启用）决定素材是否启用。
  `enable=false` 的素材 **不参与播放**（`catalog.pick()` 过滤掉），**打包时也被跳过**（`build.py` 的
  `disabled_assets()` 同时作用于产物目录与 `latest.json` 的 `assets.files`，所以老用户不会下载到它，
  但**不会**主动清理别人机器上的存量副本）。
- **分类清单以 `pet/catalog.py` 的 `CATEGORIES` 为准**（`loops` / `enabled` / 分类真相是 `categories.json`）：
  加分类要同时补 `FALLBACK` 回退链、`assets/categories.json`（`default_categories()` 会补齐）与触发点，
  并记得**行为机 / 模块 / `main.py` 的触发点要一起接**，再补测试（`tests/test_catalog.py` 有回退链断言）。
  `assets/assign_scenes.csv` 是场景需求表，不是运行时配置。`disable` 要删除对应触发点；
  其他场景仍在用的分类或素材不能连带停用。已移除定时自动待机小动作，`walk` 分类仅保留给显式请求。
- **生活活动互斥**：`PetApp._activity()` 同时约束菜单和实际处理函数，拒绝的动作不能扣币、计薪或加心情。
  桌面吹泡泡是 `ui/bubbles.py` 的透明穿透窗口，不是文字提示 `Toast`；退出动作要收起特效并停计时器。
- `prepare.py --rebuild` 会从 1 重新编号导致既有分类错位，**不要随意使用**。

## 提交与发版

- **不要擅自提交 / 推送**，只在用户明确要求时才做。
- 提交信息用中文，聚焦「为什么」。
- 发版顺序**不可颠倒**：
  1. 改 `pet/version.py` 的 `VERSION`；
  2. `python tools_cli/build.py` 打包；
  3. 建 GitHub Release 并上传整包，**核对远端 `digest` 与本地 sha256 一致、资产可下载**；
  4. **最后**才更新并推送仓库内 `update/latest.json`（它是自动更新的唯一发布源，只认 `main`）。
- **更新提醒文案人工确认门禁**：`update/latest.json` 的 `notes` 会原样显示在更新提醒弹窗里。
  后续每次发版，`notes` 文案必须先经人工确认；未确认时不得展示任何更新内容，把 `notes` 留空
  （`""`），仅提醒有新版本。AI 不得自行填写或发布未确认的 `notes`。
- 发布直接推 `main`。

## 已知坑（别再踩）

- **`setWindowFlags()` 在 Windows 上会销毁重建窗口**，调用后必须显式 `show()` 一次。
- **`updater.bat` 第一步必须 `cd /d "%~dp0"`**：`cmd` 继承噜噜的 cwd（双击启动时就是安装目录），
  而「进程 cwd 落在某目录里」会让该目录无法被 `move` / 改名，更新会一直重试到耗尽
  （现象：点了确认更新后一直停在 `ping -n 2 127.0.0.1`）。
- **解压更新包必须逐成员直接写最终路径**，不要「先 `extractall` 再改名展平」——
  杀软持句柄会让目录改名稳定吃 `WinError 5`，整包永远装不上（回归测试见
  `tests/test_program_update.py::test_prepare_program_update_denied_rename_still_stages`）。
- **样式表里不要写 `border-radius`**（`QMenu` 上尤其）：本机 `QStyleSheetStyle` 处理圆角时会写坏堆，
  之后任意一次 `show()`（如 `Sprite.show()`）直接 access violation，全量测试跑到一半整个进程崩掉，
  崩溃点看着和菜单毫无关系。菜单圆角用窗口 mask（`ui/menu.CardMenu`），
  卡片圆角走自绘 `ui/theme.draw_card()`。护栏：`tests/test_theme.py::test_menu_style_keeps_radius_off_the_menu_panel`。
  该 mask **只能由 1 位位图 `QBitmap` 生成**：`QPainterPath.toFillPolygon().toPolygon()` 转出的多边形
  喂给 `QRegion` 会以同样方式写坏堆（`setMask` 一个正矩形区域则没事）。
- 气泡跟随统一订阅 `Sprite.moved` 信号，**不要在各个交互函数里分别补气泡位置**。
- **置顶 ≠ 能压住任务栏**：噜噜是 `WS_EX_TOPMOST`，任务栏同属置顶层，走进任务栏那条带里会被压住。
  要贴着屏幕边走就用 `availableGeometry()`（工作区），别用 `geometry()`（整屏）。
  但「噜噜在哪块屏」仍要按整屏矩形判断，否则它卡在任务栏带里时会被认成主屏。
- `docs/superpowers/` 下 **2026-10-20 那份 spec / plan 是改名前的旧描述**，尚未回写，读时注意甄别；
  2026-10-21 那份（自动更新）与代码一致。
- `.gitignore` 忽略 `dist/`、`*.spec`、`config.json`、`momolulu.log`、`.superpowers/`、
  `assets/raw/`、`assets/.index.json`、`assets/id_map.csv`、`assets/prepare_report.json`、
  `assets/contact_sheet_*.png`、`assets/tray_icon.png`；`update/latest.json` **必须入库**。
