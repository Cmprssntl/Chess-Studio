# Chess Studio

[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0--only-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-brightgreen.svg)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/UI-PySide6-41cd52.svg)](https://doc.qt.io/qtforpython/)

把 **多个 UCI 引擎（Stockfish、lc0、…）**、**多种 LLM 接口方案** 和 **内置引擎**
放在同一个棋盘上的 PySide6 桌面国际象棋软件。

棋盘基于 [chess-widgets](https://github.com/leszekhanusz/chess-widgets)，规则与状态完全由
[python-chess](https://python-chess.readthedocs.io/) 驱动，界面为 Lichess 风格深色主题，
支持中文 / English。

*PySide6 chess GUI with Stockfish, LLM and built-in engines sharing one board.*

![主界面](assets/screenshot.png)

回放与评注角标：

![回放](assets/replay.png)

| 新对局设置（Lichess 风格） | 兵升变（棋盘上直接选择） |
| --- | --- |
| ![新对局设置](assets/setup.png) | ![兵升变](assets/promotion.png) |

## 功能

- **Lichess 风格棋盘**：拖拽/点击走子、合法走法提示、上一步高亮、将军红光、走子动画、棋盘翻转。
- **引擎实时分析**：右侧折叠栏实时显示评估条、深度、节点、主变线；新对局和每步后自动分析，也可随时“立即分析”。
- **走法评注**：对比落子前后的实时评估，自动标注 好着 `!`、妙着 `!!`、可疑 `?!`、错着 `?`、败着 `??`；标注在棋盘上落子棋子的右下角，导出的 PGN 也带对应符号。
- **结果角标**：被将死的王右上角标 `#`，和棋时双方王右上角各标 `=`。
- **对局回放**：棋谱按 `1. 白方 黑方` 两栏标准格式列出，点击任意一侧着法或使用 ⏮ ◀ ▶ ⏭ 回看；棋盘用橙色箭头标出走法，吃子用红框和 `×` 标记，状态栏说明被吃棋子。
- **FEN 常显**：右侧顶部固定显示当前 FEN，一键复制。
- **多引擎方案**：可保存多个 UCI 方案（Stockfish、lc0、Komodo…），白方/黑方/分析引擎分别选择。
- **多种 LLM 方案**：OpenAI 兼容接口（Ollama `/v1`、LM Studio、llama.cpp、vLLM、DeepSeek、OpenAI…）、Ollama 原生 `/api/chat`、Anthropic Messages API；可保存多套模型配置。
- **AI 教练**：按需生成 3–6 句简洁点评，不刷屏。
- **对局功能**：悔棋、提示箭头、暂停/继续引擎、认输、棋谱、复制/保存 PGN。
- **Lichess 风格开局设置**：规则选择（标准棋 / 自定义 FEN）、时间模式标签页（无限制 / 实时对局 / 通讯棋）、局时与加时输入框 + 滑块、时间预设网格（**子弹棋 / 超快棋 / 快棋 / 慢棋 / 自定义**）、1–8 强度条、引擎棋力/每步时间输入框、执弈双方卡片、单步提醒。**开局后设置锁定**，只能通过开始新对局修改。
- **兵升变选择**：兵到底线时直接在棋盘上竖排选择后/车/象/马（不可取消，避免棋局卡住）；也支持快捷键 `Q/R/B/N`。
- **醒目大棋钟**：实时对局在棋盘上方和下方各显示一块大号数字棋钟，随棋盘翻转自动交换上下方；当前走子方高亮并带绿色边框，走子后扣时/加秒并切换；超时判负。通讯与无限制对局不显示棋钟。
- **单步超时提醒**：超过设定秒数后在棋盘上方弹出显著提示（3 秒消失，带提示音）。
- **自动保存与恢复**：关闭窗口时自动保存当前对局（棋盘、走法、双方引擎、棋钟剩余时间、时间模式、引擎参数、状态、评注、翻转方向）；下次启动自动恢复。损坏或非法的自动存档会被安全丢弃并回退到新对局。
- **启动检测 UCI**：启动时若找不到任何可用 UCI 引擎，弹窗询问“是，自动下载 / 不，我有自己的方案 / 下次再说”；选择下载会后台安装 Stockfish 到 `engines/` 并在下载完成后弹出 5 秒提示（不自动重开对局）；选择“不，我有自己的方案”后不再显示该检测框。
- **引擎自动认输**：UCI 方案可设置认输阈值（单位：兵，默认 15，0 禁用）；引擎自身评估或实时分析认定劣势达到阈值时自动认输。
- **LLM 推理等级**：每个 LLM 方案可配置“不支持 / 禁用 / 启用 / Low / High / Max”，按 provider 映射到 OpenAI `reasoning_effort`、Ollama `think`、Anthropic `thinking` 预算。
- **LLM 对局上下文与认输**：走子/教练提示会附带规则、棋钟与剩余时间；允许时模型可回复 `RESIGN` 认输（方案可禁用）。
- **流式 AI 教练**：设置中可开启“AI 教练流式输出”，回答逐字显示。
- **i18n**：文案存放在 `chess_studio/lang/*.json`，切换语言后自动重建窗口。

## 快速开始

### 1. 系统依赖

Ubuntu / Debian（PySide6 运行需要 xcb 相关库）：

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip \
  libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0
```

### 2. 安装 Python 依赖

```bash
./run.sh
```

等价于：

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install "PySide6-Essentials>=6.8" "chess>=2.0"
# chess-widgets 声明依赖完整 PySide6；Essentials 已含所需模块，跳过额外 ~200MB
.venv/bin/pip install --no-deps "chess-widgets>=0.5"
```

国内网络较慢时可给 pip 加镜像，例如
`-i https://pypi.tuna.tsinghua.edu.cn/simple`。

也可以安装为包：

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/chess-studio
```

### 3. 下载 Stockfish（可选但推荐）

```bash
./scripts/download_stockfish.sh
```

二进制下载到 `engines/stockfish`（已被 `.gitignore` 排除，不随仓库分发）。
软件按以下顺序自动发现 UCI 引擎：

1. 环境变量 `STOCKFISH_PATH`
2. `PATH` 中的 `stockfish`
3. 仓库内的 `engines/stockfish`
4. 设置中为每个 UCI 方案手动指定的可执行文件

可以添加多个 UCI 方案，例如：

- `Stockfish`：`engines/stockfish`，Skill 20
- `Stockfish (club)`：同一路径，Skill 8
- `lc0`：任意 lc0 可执行文件（通用 UCI 适配器）

### 4. 配置 LLM

打开 **设置 → LLM 方案**，可添加 / 删除 / 编辑多套方案。内置示例：

| 接口类型 | Base URL | 说明 |
| --- | --- | --- |
| OpenAI 兼容 | `http://localhost:11434/v1` | Ollama、LM Studio、llama.cpp、vLLM、DeepSeek、OpenAI |
| Ollama 原生 | `http://localhost:11434` | 使用 `/api/chat` |
| Anthropic | `https://api.anthropic.com/v1` | Messages API |

Ollama 示例：

```bash
ollama serve
ollama pull qwen2.5:7b
```

配置保存在 `~/.config/chess-studio/settings.json`
（Linux，遵循 XDG；Windows 为 `%APPDATA%\chess-studio\settings.json`）。
旧版单 UCI / 单 LLM 配置会在加载时自动迁移为方案列表。

> **安全提示**
> 本仓库不包含任何 API Key。你的密钥只保存在本机配置文件中，该文件已被
> `.gitignore` 排除。请勿把 `settings.json`、`.env` 或任何含密钥的文件提交到仓库。

## 使用

右侧是可折叠栏（不是标签页）：

- **对局**：点击“开始新对局”打开 **新对局设置**（Lichess 风格：规则、时间模式、局时/加时与预设网格、强度、双方、单步提醒）；开局后这些设置锁定，大棋钟显示在棋盘上下方，侧栏只显示当前配置摘要；翻转、悔棋、提示、停止/继续引擎。
- **引擎实时分析**：选择分析引擎，开启实时分析；显示评估、深度、节点、PV；可随时“立即分析”。
- **AI 教练**：选择 LLM 方案，点击“解释当前局面”或“解释上一步”，只显示简洁点评。
- **棋谱**：标准两栏着法表（回合号 · 白方 · 黑方），点击白方或黑方着法进入回放，用 ⏮ ◀ ▶ ⏭ 或“回到当前”退出；回放期间引擎暂停，退出后自动恢复。
- 顶部 FEN 栏：当前局面 FEN + “复制 FEN”按钮。

### 开局设置、棋钟与提醒（Lichess 风格）

- 规则：**标准棋**（国际棋联标准规则）或 **自定义局面**（输入任意合法 FEN，内附标准开局重置按钮）。
- 时间模式标签页：
  - **无限制**：不设棋钟，无超时判负。
  - **实时对局**：显示各方限时（分钟）与每步加时（秒）输入框及滑块；可选择预设或手动输入自定义时间。
  - **通讯棋**：当前版本按不限时处理，无超时判负（单步提醒仍可开启）。
- 实时时间预设按 Lichess 规则分类（估算时长 = 局时 + 加时 × 2/3）：
  - **子弹棋**：`1+0`、`2+1`
  - **超快棋**：`3+0`、`3+2`、`5+0`、`5+3`
  - **快棋**：`10+0`、`10+5`、`15+10`
  - **慢棋**：`30+0`、`30+20`
  - **自定义**：其他任意局时/加时组合
- 强度：1–8 档选择器，映射到 UCI Skill Level 0–20；旁边保留可编辑的“棋力等级”和“引擎每步时间”输入框，默认填入设置默认值。
- 对弈双方：白方/黑方两张卡片内选择引擎（人类、内置引擎、UCI 方案、LLM 方案）。
- 棋钟：实时对局时，棋盘上方和下方各显示一块大号数字棋钟，随棋盘翻转交换位置；当前走子方绿色高亮；走子后扣时、加秒并切换对方；任一方超时立即判负。
- 单步超时提醒：某一步超过设定秒数后在棋盘上方显著弹出提示，3 秒后消失并伴有提示音，不判负。
- 以上配置在点击“开始新对局”后锁定，直到开始下一局。

### 自动保存与恢复

- 关闭窗口时自动保存当前对局到配置目录的 `autosave.json`（不进入仓库）。
- 下次启动自动恢复：起始局面与全部走法、对弈双方、时间模式与棋钟剩余/行棋方、单步提醒、引擎棋力/每步时间、暂停/终局状态、翻转方向、棋盘上的评注角标。
- 切换语言重建窗口时会先保存再恢复，对局不丢失。
- 若 `autosave.json` 损坏或包含非法走法/FEN，会删除该文件并正常开始新对局。
- 终局后关闭再打开仍会显示终局状态；点击“开始新对局”即可开始下一局。

### 启动引擎检测与下载

- 启动 500ms 后检测是否存在可用 UCI 引擎；没有则弹出三选一：**是，自动下载** / **不，我有自己的方案** / **下次再说**。
- 选择“是，自动下载”：后台线程下载并安装 Stockfish 到 `engines/`，不阻塞界面；完成后弹窗提示 5 秒消失，**不会自动重开对局**。
- 选择“不，我有自己的方案”：打开设置对话框，并记住该选择；之后启动不再显示检测框。


### 走法评注

评注基于分析引擎对“落子前”和“落子后”两个局面的评估差（换算成走子方视角）：

| 符号 | 含义 | 判定 |
| --- | --- | --- |
| `!` | 好着 | 引擎首选着，或明显改善局面 |
| `!!` | 妙着 | 引擎首选着且评估提升 ≥ 1.50，或直接构成杀棋 |
| `?!` | 可疑 | 损失 0.50–1.49 |
| `?` | 错着 | 损失 1.50–2.99 |
| `??` | 败着 | 损失 ≥ 3.00 |

普通着法不显示符号，但实时分析栏会显示“一般”。评注需要落子前后都有实时分析结果；
关闭实时分析后棋谱仍可正常使用，只是不会新增评注。

实时分析栏的“评注角标”开关只影响棋盘上棋子右下角
角标的显示，导出的 PGN 仍保留评注。PGN 用 NAG（`$1`–`$5`）保存，导出文本时转换为
`!` `!!` `?!` `?` `??`。

### 快捷键

`Ctrl+N` 新对局 · `Ctrl+Z` 悔棋 · `Ctrl+F` 翻转棋盘 · `Ctrl+H` 提示。

## 架构

```text
┌───────────────────────────────────────────────────────────────┐
│ 表现层 UI (PySide6)                                           │
│  MainWindow / BoardView / EvalBar / CollapsibleSection        │
│  SettingsDialog（多 UCI / 多 LLM 方案管理）                    │
└───────────────┬──────────────────────────────┬────────────────┘
                │ 信号/槽                       │
 ┌───────────────▼──────────────┐  ┌────────────▼───────────────┐
 │ 游戏状态层                    │  │ 后台服务                   │
 │ GameController               │  │ AnalysisService            │
 │  · chess.Board 唯一事实来源   │  │ EngineWorker / CoachWorker │
 │  · 回合、悔棋、终局判断       │  │ QThread，不阻塞 UI         │
 └───────────────┬──────────────┘  └────────────┬───────────────┘
                │                              │
 ┌───────────────▼──────────────────────────────▼───────────────┐
 │ 引擎抽象层 ChessEngine (ABC)                                 │
 │  best_move(board) / analyse(board) / ping() / stop() / close()│
 └───────┬───────────────┬───────────────┬──────────────────────┘
         │               │               │
 ┌───────▼──────┐ ┌──────▼───────┐ ┌─────▼────────────────────┐
 │ UCIEngine    │ │ LLMEngine    │ │ Random / Greedy /        │
 │ 多个 UCI 方案 │ │ 多 provider  │ │ Minimax（纯 Python）     │
 └──────────────┘ └──────────────┘ └──────────────────────────┘
```

关键设计：

- **单一事实来源**：`GameController.board` 与 `BoardView` 共用同一个 `chess.Board`；
  鼠标走子和引擎走子都通过 `BoardWidget.play_move()` 推入同一个棋盘。
- **方案化引擎**：`AppSettings.uci_profiles` / `llm_profiles` 保存多套配置，引擎 id 使用
  `uci:<profile-id>` / `llm:<profile-id>`；UI 只依赖 `ChessEngine` 抽象。
- **多 LLM 适配**：`LLMClient` 根据 `provider` 选择 OpenAI 兼容、Ollama 原生或
  Anthropic 请求格式；走法解析与随机回退逻辑共用。
- **线程边界**：Stockfish 搜索、LLM HTTP、分析、教练全部在 `QThread` 中执行，
  用 generation token 丢弃过期结果，避免阻塞 Qt 事件循环。
- **实时分析**：`AnalysisService` 使用独立的 Stockfish 进程，启动、新对局和每步后
  自动请求，与对局引擎互不阻塞。
- **i18n**：文案是纯 JSON（见下），切换语言后自动重建窗口。

## 项目结构

```text
chess/
├── chess_studio/
│   ├── app.py                 # QApplication 入口
│   ├── config.py              # UCI/LLM 方案、JSON 设置、自动发现
│   ├── i18n.py                # JSON 文案加载器
│   ├── lang/
│   │   ├── zh.json            # 中文文案
│   │   └── en.json            # 英文文案
│   ├── engines/
│   │   ├── base.py            # ChessEngine ABC + EngineResult
│   │   ├── uci.py             # 通用 UCI 适配器
│   │   ├── llm.py             # OpenAI / Ollama / Anthropic 适配器（流式/推理/认输）+ 教练
│   │   ├── download.py        # Stockfish 下载与安装
│   │   ├── builtin.py         # 随机 / 贪心 / Minimax
│   │   └── registry.py        # 动态引擎选项与工厂
│   ├── game/
│   │   ├── controller.py      # 对局状态机、引擎调度
│   │   ├── analysis.py        # Stockfish 分析服务
│   │   ├── annotate.py        # 走法评注、PGN NAG/符号
│   │   ├── clock.py           # 棋钟（可单测的纯 Python，含恢复与补零格式化）
│   │   ├── setup.py           # 开局设置、Lichess 时间分类与预设、强度映射
│   │   ├── autosave.py        # 当前对局自动保存/恢复与评注序列化
│   │   └── workers.py         # QThread workers（含流式教练、认输信号）
│   └── ui/
│       ├── main_window.py     # 主窗口 + 折叠栏 + 棋谱回放
│       ├── board_view.py      # 输入锁、棋盘上升变选择、提示/回放箭头、评注/将死/和棋角标
│       ├── collapsible.py     # 折叠栏组件
│       ├── game_setup.py      # Lichess 风格新对局对话框（时间标签/预设网格/强度/双方）
│       ├── settings_dialog.py # 多方案设置对话框
│       ├── toast.py           # 棋盘上方自动消失的提示条
│       ├── widgets.py         # 评估条、大号棋钟卡片
│       └── theme.py           # 深色 QSS
├── assets/                    # 截图与图标
├── scripts/                   # Stockfish 下载脚本
├── tests/                     # unittest 测试
├── run.sh
├── pyproject.toml
└── LICENSE
```

## 国际化（i18n）

所有界面文案都在 `chess_studio/lang/` 下，一种语言一个 JSON 文件：

```json
{
  "app.name": "Chess Studio",
  "button.start_game": "开始新对局",
  "status.your_turn": "轮到你"
}
```

- 键名用于 `tr("key")` 查找；缺失的键会回退到默认语言（中文），再回退到键名。
- 两种语言必须保持相同的键集合，`tests/test_i18n.py` 会校验，并检查代码里
  所有 `tr("...")` 字面量键都有翻译。
- 新增语言：复制 `zh.json` 为 `<code>.json` 并翻译，然后在
  `chess_studio/i18n.py` 的 `LANGUAGES` 中登记 `(code, 显示名)`。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check chess_studio tests scripts
```

覆盖：

- LLM 输出解析（UCI、SAN、`MOVE:` 标记、代码块、升变、非法走法）
- LLM 引擎端到端（模拟 OpenAI 兼容服务器、重试、回退、教练）
- 内置引擎合法性、Minimax 一步杀
- 设置 JSON 往返、旧版单方案迁移、多方案辅助函数与失效引用修复
- 中英文字典键一致性、JSON 文件与加载结果一致、`tr()` 字面量键覆盖
- 走法评注阈值、黑白视角换算、杀棋评分、PGN 符号导出
- 棋钟倒计时/加秒/超时判定/暂停恢复/存档恢复/补零格式、Lichess 时间分类（子弹/超快/快/慢棋）与预设键、强度 1–8 映射、FEN 校验
- LLM 推理等级映射、`RESIGN`/`认输` 识别、认输开关、流式输出（三种 provider）
- 新增配置字段往返、旧配置时间模式迁移与非法值回退
- 自动存档往返、自定义起始 FEN 恢复、非法走法/FEN/损坏文件拒绝
- 回放吃子/走法箭头、棋子右下角评注角标、双方王和棋 `=`、两栏棋谱、评注开关
  （离屏 UI 冒烟）
- 棋盘上升变选择（不可取消、点击/快捷键）、开局设置锁定、大棋钟显示/翻转、单步提醒弹窗与提示音、
  下载不自动重开 + 5 秒提示、启动检测“不再显示”、关闭自动存档与下次启动自动恢复（离屏 UI 冒烟）
- Stockfish UCI 集成（检测、走子、分析；未安装时自动跳过）

无显示器冒烟测试：

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m chess_studio
```

## 常见问题

**启动时报 `Could not load the Qt platform plugin "xcb"`**
安装上面的 `libxcb-*` 系统库；Wayland 下也可以尝试 `QT_QPA_PLATFORM=wayland`。

**引擎实时分析一直不可用**

1. 打开设置确认 UCI 方案的“可执行文件”路径正确，点击“检测 UCI 引擎”。
2. 确认分析引擎下拉框选中的方案有有效路径。
3. 也可以运行 `./scripts/download_stockfish.sh`，或在命令行执行 `stockfish` 验证。
4. 分析失败时右侧会显示具体错误，不会静默失败。

**LLM 返回 404 / 连接失败**

- OpenAI 兼容方案通常需要 Base URL 以 `/v1` 结尾。
- Ollama 原生方案使用 `http://localhost:11434`，不需要 `/v1`。
- 先点“检测 LLM 接口”。

**LLM 总是走随机棋**
查看 AI 教练/状态里的错误；小模型经常输出非法走法，建议 7B 以上模型、温度
0.1–0.3。解析器支持 `MOVE: e2e4`、`e2-e4`、SAN（如 `Nf3`）。

**分析/对局卡顿**
Stockfish 和 LLM 都在后台线程运行；低配机器可把每步限时降到 0.2–0.5 秒，
减少 Stockfish 线程/哈希，或关闭实时分析。

## 路线图

- 棋盘主题切换、棋谱/CSS 主题编辑器
- 加载 FEN / 导入 PGN 并回放
- 多引擎联赛（自动循环对局、ELO 统计）
- LLM 流式输出与“混合引擎”（Stockfish 选点 + LLM 解释）
- 开局库、胜率曲线

## 许可证

本项目以 **GNU General Public License v3.0 only** 发布，全文见 [LICENSE](LICENSE)。

依赖项目遵循其各自许可证：

- [python-chess](https://github.com/niklasf/python-chess) — GPL-3.0-or-later
- [chess-widgets](https://github.com/leszekhanusz/chess-widgets) — GPL-3.0-or-later
- [PySide6](https://www.qt.io/qt-for-python) — LGPL-3.0 / GPL-3.0 / 商业许可
- [Stockfish](https://stockfishchess.org/) — GPL-3.0-or-later（不随仓库分发）

> 本项目通过 UCI 协议调用 Stockfish 可执行文件，不包含 Stockfish 源码或二进制。
