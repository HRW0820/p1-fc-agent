# p1-fc-agent

> P1 阶段项目：不依赖框架，徒手交付一个**真模型的 Function Calling Agent**（M1 里程碑）。
> 第一次见到这个仓库：装好 `uv`，照「快速开始」四步走，两分钟内能看到第一条回答。

## 它能做什么（M1 验收形态）

- 裸调 OpenAI 兼容 API + 原生 Function Calling（`tool_calls`），模型是 DeepSeek
- FastAPI 服务壳，`/ask` 接口 SSE 流式返回每一步（模型的话、工具结果、最终答案）；每条流一本成本账，账单跟着最后一条 `done` 推给客人
- 3 个工具（天气 / 人口 / 计算器），一轮里的几张卡并行执行
- 工具失败 → 错误转 Observation → 模型自纠错
- 单次请求成本上限（保险丝），按北京时间分时计价

## 架构图

```
            curl / 客户端
                 │ POST /ask（一条 SSE 流）
                 ▼
┌───────────────────────── app.py ─────────────────────────┐
│ ask_stream：进门先建一本账 Budget（价目表 = 进门时刻的价）  │
│   每来一条事件就用 sse() 包成一条，递到传送带上              │
└───────────────┬─────────────────────────────────────────┘
                ▼
┌────────────────── fc_loop.react_events ──────────────────┐
│ 一轮 = 问模型一次 → 它递的几张卡用 gather 同时执行 → 递回去  │
│ 模型不再递卡就是最终答案；钱超了或跑满 8 轮就停              │
└──────────┬──────────────────────────────┬────────────────┘
           ▼                              ▼
┌──────────────── llm.chat ────────┐   ┌──────── calling.execute ───────┐
│ 带上工具说明书（tool_spec 瘦身版） │   │ read_call 填表 → tools.py      │
│ POST https://api.deepseek.com    │   │ 天气、人口查假账本；计算器是真的 │
│ 回执里有 usage：账本靠它算钱       │   │ 出错不抛，包成错误消息递回模型   │
└──────────────────────────────────┘   └────────────────────────────────┘
```

一次 `/ask` 走过的路：`app.ask_stream` 建账本 → `fc_loop.react_events` 一轮一轮问模型 → 模型递的卡交给 `calling.execute` 填表、执行 → 结果递回模型 → 模型给出最终答案 → `done` 带着账单收尾。

## 目录结构

```
p1-fc-agent/
├── src/p1_fc_agent/
│   ├── app.py          # FastAPI 壳：/ask、/echo、/calculator、/stream 等接口，SSE 流在这里包
│   ├── sse.py          # SSE 的两种打包方式
│   ├── fc_loop.py      # FC 版 ReAct 循环：一轮 = 问模型 + 并行执行它递的卡
│   ├── calling.py      # 说明书（tool_spec）、填表（read_call）、执行（run / run_io）
│   ├── tools.py        # 三张 Pydantic 表格 + 计算器
│   ├── errors.py       # 工具出错的统一出口（类别 / 错在哪 / 怎么改）
│   ├── llm.py          # 调 DeepSeek 的最小封装 + 价目表、分时计价
│   ├── budget.py       # 账本：记 token、算钱、超上限喊停
│   ├── structured.py   # 结构化输出：让模型按一张表格回答
│   ├── react_loop.py   # 文本协议的旧版循环（W3 对照实验用，/ask 已不用它）
│   └── *_demo.py 等     # W1 的 asyncio / 海关 / 韧性演示，学习期留下的
├── experiments/        # W1 并发实验、W3「文本协议 vs Function Calling」对照实验（脚本 + 结果）、M1 验收脚本
├── tests/              # pytest 规格，188 条，没有一条花过钱
├── pitfalls.md         # 踩坑日志（面试弹药库）
└── uv.lock
```

## 安全约定

- API key 一律放 `.env`，**绝不进仓库**（`.gitignore` 已配置）
- 提交前自查 `git diff` 里有没有密钥

## 快速开始

需要 Python ≥ 3.13 和 [uv](https://docs.astral.sh/uv/)。以下命令都在仓库根目录跑。

第一步，装依赖：

```bash
uv sync
```

第二步，放 key。在仓库根目录新建 `.env`，写一行 `DEEPSEEK_API_KEY=你的key`（这个文件在 `.gitignore` 里，不会进仓库）。不改文件也行：设一个同名的环境变量。

第三步，跑测试。测试不打真电话，没有 key 也能跑：

```bash
uv run pytest -q
```

最后一行应该是 `188 passed`。

第四步，起服务：

```bash
uv run uvicorn p1_fc_agent.app:app --port 8000
```

另开一个终端，问 Agent 一个问题。`-N` 关掉 curl 的缓冲，才能看到事件逐条到达；`X-API-Key` 读的是环境变量 `P1_API_KEY`，没设时默认是 `dev-key`：

```bash
curl -N -X POST http://127.0.0.1:8000/ask -H "X-API-Key: dev-key" -H "Content-Type: application/json" -d '{"question":"北京和上海今天的气温相差多少度？"}'
```

`/ask` 每一轮推一条 `step`（模型这一轮说的话，递了卡时通常是空的），一轮里的几张卡同时执行、每张推一条 `observation`（带 `tool` 名和工具结果），最后是 `final`（最终答案）和 `done`（带这一条流的账单 `bill`：电话次数、token、花了多少元）。中途出错会推一条 `error`，`done` 照旧有。

账单里的 `spent` 按**请求进来那一刻**的价目表算。DeepSeek 按北京时间分峰谷：周一到周五 9–12 点、14–18 点是高峰价，其余时段和周末是空闲价，高峰是空闲的两倍。同一道问题，下午四点问和晚上八点问，账单差一倍。

## 接口一览

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | /health | 健康检查 |
| POST | /echo | 原样回话（W2-S1） |
| GET | /tools/{tool_name} | 查工具的参数 Schema（W2-S2） |
| POST | /calculator | 四则运算，需要请求头 `X-API-Key`（W2-S2） |
| POST | /stream | 把一段文字逐字推流（W2-S3） |
| POST | /ask | FC 版 Agent：真模型 + 三个工具 + 并行调用 + 成本上限，流式返回每一步，需要请求头 `X-API-Key` |

## 模块导览

**一条请求经过的四个文件**

- `app.py`：FastAPI 壳。`ask_stream` 只做三件事——建账本、把循环吐出的每条事件用 `sse()` 包一下递出去、最后递一条带账单的 `done`。`call_model = llm.post` 是默认的电话线，测试用 `monkeypatch` 换成假模型，所以全量测试没有一条花过钱。
- `fc_loop.py`：FC 版 ReAct 循环。`execute` 执行一张卡（填错、工具出错都不往外抛，包成错误消息递回模型）；`react_events` 一轮一轮问模型，把它一轮递的几张卡用 `asyncio.gather` 同时执行、按递卡顺序递回去；`run_react` 只要最后那句回答。还收 `temperature`、`budget`（可以不传）和 `latency`（演示并行用）。
- `calling.py`：`tool_spec` 把一张 Pydantic 表格变成模型看的说明书（只留模型用得上的部分）；`read_call` 把模型递回的卡填进表格过安检；`run` / `run_io` 执行填好的表格。
- `tools.py`：三张表格就是工具。类文档字符串是工具描述，`Field(description=…)` 是参数说明；`WeatherQuery` 和 `PopulationQuery` 共用表头 `CityForm`，`unit` 是可选的枚举。天气和人口查的是假账本（只有北京、上海、广州），查不到回「未知城市」；计算器拆成 `calculate`（出错就抛，给循环用）和 `run_calculator`（出错不抛，给 HTTP 接口用）。

**钱和错**

- `llm.py`：`load_api_key()` 读 key，`chat()` 发一段对话，`cost(usage, price)` 算这一通多少钱。`PRICE` 是空闲时段单价，`PRICE_PEAK` 是高峰单价；`is_peak(now)` 判断某一刻是不是高峰，`price_at(now)` 回那一刻该用的价目表。时钟从参数递进来，测试里固定住。
- `budget.py`：`Budget(limit_yuan=…, price=…)` 每打完一通 `charge(usage)` 记一笔，`report()` 出账单；累计超过上限时 `charge` 抛 `OverBudget`，循环不再打下一次电话。上限是打完电话才检查的，所以最多会超一通的钱。
- `errors.py`：`error_message(kind, message, hint)` 把「哪一类错、错在哪、怎么改」写成一段 JSON。卡填错是 `bad_arguments`，工具自己抛的 `ToolError` 带着它写的类别和改法，剩下的异常归 `tool_crashed`。

**其他**

- `sse.py`、`structured.py`：SSE 打包；让模型按表格回答（`ask_json` + `parse`）。
- `react_loop.py` 和 `*_demo.py`：学习期留下的。`react_loop` 是文本协议的旧循环，W3 的对照实验拿它和 `fc_loop` 比；几个 `*_demo.py` 是 W1 的 asyncio 演示。`/ask` 已经不用它们，留着是为了对照。
- `experiments/`：`w1_experiments.py` 是 W1 的并发实验；`w3_compare.py` 是 W3 的对照实验脚本（同一个问题分别跑文本协议和 Function Calling，各跑 10 遍，比 `temperature=0` 和 `0.7`），结果在同目录的 `w3_compare_results*.json` 里。
- `experiments/m1_acceptance.py`：M1 验收脚本。对照 P1 验收清单里机器查得到的三项——测试全绿、`/ask` 有 3 个工具 / 流式 / 并行 / 成本上限、`pitfalls.md` 条数、提交次数——每项印一行 ✓ 或 ✗。不花钱，在仓库根目录跑 `uv run python experiments/m1_acceptance.py`。

## 已知局限

- **工具是假的**：天气和人口只有北京、上海、广州三个城市，数字是写死的；计算器是真的，但用 `eval` 求值（字符集校验过），教学用，生产环境应换成 `ast`。
- **账本的价目表在客人进门那一刻定**：一条流跨过 12:00 或 18:00 不会中途换价。法定节假日没有算进去——DeepSeek 节假日按空闲价收，我们会按高峰价多算。
- **上限最多会超一通电话的钱**：`charge` 是打完电话才检查的。上限 0.01 元对正常问题形同虚设，先碰到的是 `MAX_STEPS = 8`；只有在高峰、缓存又没命中时，钱包才会先到。
- **没有对话历史**：每次 `/ask` 只带当次的问题，上一轮流里说过的话不会带到下一条流。
- **流出错时客人只看到一句「输出中断，请重试」**：细节（包括没放 key）在服务端日志里，要用 `logger.exception` 那一行去看。
- **`X-API-Key` 只是演示**：默认 `dev-key`，不是真的鉴权。
- **账单是算出来的，不是 DeepSeek 扣的数**：以开放平台「用量信息」页面为准；单价变了要改 `llm.PRICE`。

## 测试

```bash
uv run pytest
```
