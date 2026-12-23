# 噜噜（momolulu）

一只住在 Windows 桌面上的水豚挂件。无边框置顶窗口循环播放 GIF 动图，带行为状态机、
自主走动、绕屏散步、贴边隐藏、鼠标穿透，以及番茄钟 / 喝水·久坐 / 吃饭 / 整点报时提醒，
并支持启动时自动检查的素材热更与主程序自动更新。

- 仓库：<https://github.com/zhuolk/momolulu>
- 当前版本：`0.3.7`（见 `pet/version.py`）
- 平台：Windows

## 特性

- **GIF 动画挂件**：透明无边框、置顶，播放 `assets/processed/` 里的动图。
- **待机与点击**：闲下来会做小动作、自动横穿或入睡，电脑连续锁屏满 3 分钟也会自动睡着；单击露出疑惑表情，快速连点则生气。
- **表情细节**：启动或从贴边隐藏恢复时播放 `showup`，结束后回到待机；
  正式睡着后被叫醒先演一次 `awake` 再回神；番茄钟专注期间一直「思考」（待机素材换成 `think`）；
  久坐提醒触发时动一动（`sport`）；拖拽时继续保持当前动画播放，不切换到其他素材。
  心情、活力或饱腹持续偏低时分别进入 `unhappy-idle`、`tired-idle`、`hungry-idle` 持续待机，
  回到警戒线以上才恢复普通待机，不弹文字提示。
- **自主走动**：待机久了会在桌面上慢慢走（约 40px/s），碰到屏幕边缘折返并转身。
- **待机自动横穿**：待机满 3 分钟后会按当前位置选方向，在所在屏的工作区里以约 70px/s 水平走到左缘或右缘，
  走完回待机；缺 `move-left` / `move-right` 对应素材时不会走。
- **生日唱歌**：12 月 24 日处于待机状态时，每 5 分钟按 50% 几率播放一次 `sing` 并显示「Happy Birthday to You ~」气泡，持续 30 秒；没抽中则等下一轮，到点时不是待机则等回到待机再判定。`sing` 结束时，气泡同步收起。
- **绕屏散步**（右键「搞搞震 ▸ 散步」）：先瞬移到屏幕右下角，再沿屏幕边缘逆时针走一圈，
  四角各逆时针转 90° 保持脚贴边，走完落回待机，中途拖拽即中止。贴着**任务栏上沿**走，
  不会钻进任务栏那条带里被压住。
- **贴边隐藏**：拖到屏幕左右边缘、触碰到边缘后松手才缩进屏幕外，只露 24px 桔子窄条；把窄条拖离边缘才恢复。
- **鼠标穿透双模式**：交互模式可拖拽；穿透模式不拦截鼠标点击。
- **提醒模块**：番茄钟、喝水 / 久坐提醒、吃饭提醒、整点报时（各自独立开关）；喝水 / 久坐到点会在噜噜上方冒泡 6 秒，并播放对应表情动画。设置面板保存新的喝水 / 久坐间隔后，对应提醒从保存时刻按新间隔重新计时。
- **自动更新**：启动时探测远端清单，素材静默热更、主程序弹窗确认后下载整包自替换。
- **开机自启**：在设置面板的「噜噜」页勾选，写入注册表 `Run` 项（项名 `Momolulu`）。

## 安装与运行

### 直接使用

到 [Releases](https://github.com/zhuolk/momolulu/releases) 下载最新整包 `momolulu-<版本>.zip`，
解压后运行 `momolulu.exe`。**必须保留整个目录**（含 `_internal/` 运行时与 `assets/`），单拿一个 exe 无法运行。

> **被 SmartScreen 拦住（"Windows 已保护你的电脑"）怎么办**
>
> 程序没有做代码签名，而下载来的 zip 带有「来自网络」标记，解压时这个标记会传给每个文件，
> 于是 exe 会被 SmartScreen 拦截。**解压前**先给 zip 解除锁定即可避免：
> zip 右键 → 属性 → 勾选底部的「解除锁定」→ 确定，然后再解压。
> 已经解压了就在 PowerShell 里对解压目录补一刀：
>
> ```powershell
> Get-ChildItem "解压目录" -Recurse -File | Unblock-File
> ```

### 从源码运行

```powershell
python -m pip install -r requirements.txt
python main.py
```

需要 Python 3.10.4、PyQt5 5.15.11、Pillow >= 11。脚本模式不会执行自动更新
（源码目录不是可替换的安装目录）。

## 右键菜单

- **显示 / 隐藏噜噜**、**交互模式 / 穿透模式**
- **实用工具**：番茄钟（包含开始 / 暂停、跳过、重置）、喝水提醒、久坐提醒、吃饭提醒、整点报时
- **搞搞震**：散步、听歌、吹泡泡，每次成功开始增加 5 点心情（上限 100）。泡泡从噜噜身边逐渐飘满当前屏幕，约 6 秒后淡出，不挡鼠标。
- **睡觉**：点击后先播 `sleep1` 入场，再循环 `sleep2` 满 10 秒，随后播 `sleep` 正式入睡并恢复活力；入睡过程中或睡着后再点一次都会叫醒。电脑连续锁屏满 3 分钟且噜噜正处于普通待机（含低值待机）时才会直接进入正式睡眠；上班、专注、搬砖、走路或已经睡着等其他状态不会被锁屏打断。解锁不会自动叫醒，仍由手动操作叫醒。
- **干饭**：西瓜花 5 币，饱腹和心情各加 20；汉堡花 30 币，两项各加 30。余额不足不能购买。
- **打工**：上班和搬砖默认每分钟赚 1 币。上班加快心情消耗，搬砖加快活力消耗；点当前工种下班后才能换工种。

这四项活动互斥：活动期间其他入口置灰，结束后重新开放。右键菜单顶部显示数值摘要，左键托盘图标可查看状态卡。

- **立即更新到 x.y.z**（检测到新版时才出现）
- **设置**（开机自启开关在设置面板内）、**关于**、**退出**

## 素材

素材与程序分离，放在与 exe 平级的 `assets/` 目录，替换素材无需改代码（改完仍需重新打包才分发）：

- `assets/processed/`：桌宠实际引用的动图，命名必须为 `lulu_xxx.gif`。
- `assets/categories.json`：分类结构、每张图的实测轨道与是否可循环。每张素材带一个
  **是否可循环**属性（`loops` 字段）：可循环的一直播，标成「只播一次」的播完最后一帧就回待机。
  缺省（或旧版没有这字段）一律按可循环处理。
- `assets/raw/`：原始采集件（不入库）。

管线不做去背：首帧自带透明度的素材走透明轨，不透明素材放进圆角卡片。`enabled=false` 的 GIF 不播放、不打包，也不列入自动更新清单。

素材管线流程：

```powershell
# 1. 将 GIF 放入 assets/raw/
python tools_cli/prepare.py            # 编号 / md5 去重 / 分类登记（高帧率素材需放宽参数）
python tools_cli/contact_sheet.py      # 生成预览接触表，人工看图
# 2. 生成待填清单，填好每张图的分类与是否可循环
python tools_cli/assign.py --template assets/assign.csv
python tools_cli/assign.py assets/assign.csv --prune   # 落盘，并清掉已删素材的悬空引用
python tools_cli/build.py              # 打包
```

清单是带表头的 CSV `file,category,loop,enable`，一张图想归多个分类就写多行（如吃 / 喝共用一张），
`loop` 和 `enable` 填 `true` / `false`（留空表示不改动）。清单里点名的素材会先摘出原分类再按清单归位，
没点名的完全不动。

当前有 31 个动作分类，另有 `unassigned`；分类与回退规则见 `pet/catalog.py`。43 张 GIF 中启用 34 张。散步只用 `stroll`，待机横穿只用对应方向的 `move-left` / `move-right`，缺素材时不会走。饱腹偏低用 `hungry-idle`，暂与 `unhappy-idle` 共用 `lulu_032.gif`。

待机节奏可在程序目录的 `config.json` 里调整（这些高级项不在设置面板展示）：
`pet.state_intervals.idle_to_move`（横穿间隔，默认 180 秒）、`pet.idle_move_chance`（触发概率，默认 1.0）、
`pet.state_intervals.idle_to_sleep`（自动入睡前需连续待机的秒数，默认 1800）。

## 开发

```powershell
python -m pytest -q -p no:cacheprovider   # 0.3.7 共 523 个用例
python tools_cli/build.py                 # 打包到 dist/momolulu/，产出 dist/momolulu-<版本>.zip 与 dist/latest.json
```

目录结构：

```
main.py          程序入口：PetApp 组装窗口 / 行为机 / 模块 / 托盘 / 自动更新接线
pet/             核心层（窗口、行为状态机、走动/散步、贴边、托盘、更新…）
modules/         功能模块层，统一 enable/tick/disable
ui/              托盘菜单、设置对话框、气泡提示、更新弹窗
tools_cli/       开发工具（素材预处理 / 清单整理 / GIF 流水线 / 接触表 / 打包），不进产物
tests/           pytest 用例
assets/          素材（外置，不打进 exe）
update/latest.json  自动更新清单（发布源，必须入库）
```

## 自动更新

启动 5 秒后检查一次远端 [`update/latest.json`](https://raw.githubusercontent.com/zhuolk/momolulu/main/update/latest.json)
（仅打包版执行）：

- **素材热更（静默）**：比对清单里的 `assets.files` 与本地，有差异就后台下载替换，无需发新版本号。
- **主程序更新（弹窗）**：本地版本低于远端时弹窗，用户同意后下载整包、校验 sha256 与体积，
  再由外部 `updater.bat` 在进程退出后完成目录交换（程序无法自己覆盖自己），并保留用户 `config.json`。

发布流程：改 `pet/version.py` → 运行 `tools_cli/build.py` → 建 GitHub Release 上传整包 →
更新仓库内 `update/latest.json`。

## 许可

素材来自网络，仅供个人学习使用。
