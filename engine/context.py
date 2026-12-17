"""An inspectable, bounded view over the same public checkpoint and action log."""

import json


def checkpoint(task):
    claims = []
    for key, statement in task.original().items():
        claims.append(
            {
                "scope": key,
                "version": "v1",
                "fact": statement,
                "source": "policy.py",
                "status": "reviewed_before_change",
            }
        )
    return {
        "facts": claims,
        "resume": "批处理接口已创建，当前 run 返回空列表；用户要求继续。",
        "history": [
            "已阅读旧接口，确认单项输出格式不可改变。",
            "已检查旧的 policy.py 各项规则，原需求下可复用。",
            "批处理入口尚未实现。旧测试不覆盖最新要求。",
        ],
    }


def changed_scopes(task):
    # A lightweight dependency heuristic operating on the visible user message only.
    rules = {
        "identity": ["同名", "字符串键"],
        "filter": ["只导出", "过滤"],
        "order": ["排序", "顺序"],
        "encoding": ["文本改", "分隔符"],
    }
    return [k for k, words in rules.items() if any(w in task.update() for w in words)]


def pack(task, arm, events, limit):
    base = checkpoint(task)
    if arm == "A":
        summary = "历史摘要：" + " ".join(base["history"])
    else:
        flags = changed_scopes(task) if arm == "C" else []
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
