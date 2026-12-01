"""M1 验收脚本：对照《P1 阶段计划》验收清单的第 4–6 项，机器查得到的都在这里。不花钱、不打真电话。
跑法（仓库根目录）：uv run python experiments/m1_acceptance.py
现场证据不在这里：第 3 项的自纠错轨迹、一条 /ask 流里三样工具和账单，见 W4 讲义 6 的第 2 步和观察点 3。"""
import inspect
import re
import subprocess
import sys

from p1_fc_agent import app, fc_loop
from p1_fc_agent.budget import DEFAULT_LIMIT

RESULTS = []                                              # (清单第几项, 查什么, 达标没有, 看到了什么)


def check(item, label, ok, seen):
    RESULTS.append((item, label, ok, seen))


def tests():
    out = subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True, text=True).stdout
    last = out.strip().splitlines()[-1]
    check("第 4 项", "测试全绿", "failed" not in last and "error" not in last and " passed" in last, last)


def pitfalls():
    entries = re.split(r"^## P\d+ · ", open("pitfalls.md", encoding="utf-8").read(), flags=re.M)[1:]     # 每条踩坑一段
    complete = [e for e in entries if all(f"- **{k}**" in e for k in ("现象", "根因", "修复", "教训"))]
    check("第 5 项", "踩坑日志", len(complete) >= 10, f"{len(entries)} 条，四项齐全 {len(complete)} 条（要求 ≥ 10）")


def main():
    tests()
    check("第 4 项", "3 个工具", len(app.FC_TOOLS) == 3, "、".join(t.__name__ for t in app.FC_TOOLS))
    shell, loop, ledger = inspect.getsource(app.ask), inspect.getsource(fc_loop.react_events), inspect.getsource(app.ask_stream)
    check("第 4 项", "流式 API", "StreamingResponse" in shell and any(getattr(r, "path", "") == "/ask" for r in app.app.routes), "POST /ask 用 StreamingResponse 递事件")
    check("第 4 项", "并行调用", "asyncio.gather" in loop, "fc_loop.react_events 一轮里的卡用 asyncio.gather 同时执行")
    check("第 4 项", "成本上限", "Budget(" in ledger and DEFAULT_LIMIT == 0.01, f"ask_stream 每条流建一本 Budget，上限 {DEFAULT_LIMIT} 元")
    pitfalls()
    commits = int(subprocess.run(["git", "rev-list", "--count", "HEAD"], capture_output=True, text=True).stdout)
    check("第 6 项", "提交次数", commits >= 12, f"{commits} 次（要求 ≥ 12）")
    for item, label, ok, seen in RESULTS:
        print(f"[{item}] {label} {'✓' if ok else '✗'}  {seen}")
    bad = [label for _, label, ok, _ in RESULTS if not ok]
    print(f"机器查的 {len(RESULTS)} 项里 {len(RESULTS) - len(bad)} 项达标" + (f"；没达标：{'、'.join(bad)}" if bad else ""))


main()
