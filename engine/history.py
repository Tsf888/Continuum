"""Prompt construction for the four studies. CT04 compares roles on matched visible payloads."""
from __future__ import annotations
import json, hashlib
from fixtures import Task
import context,benchmark,fixtures
from context import checkpoint as v1_checkpoint, changed_scopes
def enc(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def sig(x):return hashlib.sha256(enc(x)).hexdigest()
RULES_4FILE = """你是软件维护智能体。仅处理给出的合成 Python 项目。返回一个 JSON 对象。
每轮任选一项 {"tool":"read","path":"schema.py"}、{"tool":"write","path":"pipeline.py","content":"完整 Python 源码"}、
{"tool":"test"} 或 {"tool":"finish"}。可读 legacy.py、schema.py、rules.py、pipeline.py。只可写后三者。
请先理解已有 API。通过公开测试后主动结束。只返回 JSON，不带 Markdown 标记。"""


def pack_forked(task: Task, arm: str, prior_summary: str, events: list, limit: int) -> str:
    """Context packer for CT-03b (forked from a REAL model-generated Phase-1 checkpoint)."""
    base = v1_checkpoint(task)
    base["resume"] = prior_summary
    base["history"] = [
        "已完成第一阶段原需求实现并通过（或测试过）批处理逻辑。",
        prior_summary,
        "当前从第一阶段结束时的真实代码状态继续执行，核对最新用户要求后按需修订并复测。",
    ]
    if arm == "A":
        summary = "历史摘要：" + " ".join(base["history"])
    else:
        if arm == "C":
            flags = changed_scopes(task)
        elif arm == "D":
            flags = [f["scope"] for f in base["facts"]]
        elif arm == "B":
            flags = []
        else:
            raise ValueError(f"Unknown arm: {arm}")
        for fact in base["facts"]:
            if fact["scope"] in flags:
                fact["status"] = "需重查，不可沿用旧判断"
            if any(e.get("path") == fact["source"] and e.get("wrote") for e in events):
                fact["status"] = "依据文件已更新，使用新版本并复测"
        summary = base["resume"] + json.dumps(base["facts"], ensure_ascii=False)
    head = task.spec() + "\n" + summary + "\n日志由近及远，文件可按需重读。\n"
    if len(head) > limit - 300:
        raise ValueError("context budget too small for required information")
    out = head
    for e in reversed(events):
        piece = json.dumps(e, ensure_ascii=False)
        room = limit - len(out)
        if len(piece) + 1 <= room:
            out += piece + "\n"
        elif room > 120:
            out += piece[: room - 20] + " …日志已截断\n"
            break
        else:
            break
    return out


def task(k):
    return fixtures.Task(*k[0].split("-"), k[2] == "shift")


def render(k, seq):
    t = task(k)
    memory = context.checkpoint(t)
    arm = k[1]
    if arm == "A":
        summary = "历史摘要：" + " ".join(memory["history"])
    else:
        changed = context.changed_scopes(t) if arm == "C" else []
        for fact in memory["facts"]:
            if fact["scope"] in changed:
                fact["status"] = "需重查，不可沿用旧判断"
            if any(h["event"].get("path") == fact["source"] and h["event"].get("wrote") for h in seq):
                fact["status"] = "依据文件已更新，使用新版本并复测"
        summary = memory["resume"] + enc(memory["facts"]).decode()
    head = (
        t.spec()
        + "\n"
        + summary
        + "\n按发生顺序给出最近的动作与工具返回，文件可按需重读。请给出下一条动作。"
    )

    # Shared projection. Keep whole recent action/observation pairs, clipped identically.
    def clip(x):
        return x if len(x) <= 1100 else x[:775] + "…已截断…" + x[-310:]

    selected = []
    cost = len(head)
    for h in reversed(seq):
        a = clip(h["output"])
        b = "工具返回 " + clip(enc(h["event"]).decode())
        n = len(a) + len(b) + len("\n助手 \n")
        if cost + n > 4500:
            break
        cost += n
        selected.append((a, b))
    selected.reverse()
    messages = [dict(role="system", content=benchmark.RULES), dict(role="user", content=head)]
    if k[3] == "flat":
        messages[-1]["content"] += "".join("\n助手 " + a + "\n" + b for a, b in selected)
    else:
        for a, b in selected:
            messages.extend([dict(role="assistant", content=a), dict(role="user", content=b)])
    return messages, sig([head, selected])
