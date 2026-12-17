"""Exact three-file policy instructions and allowed actions."""
import hashlib
import sandbox
RULES = """你是软件维护智能体。仅处理给出的合成 Python 项目。返回一个 JSON 对象。
每轮任选一项 {"tool":"read","path":"policy.py"}、{"tool":"write","path":"batch.py","content":"完整 Python 源码"}、
{"tool":"test"} 或 {"tool":"finish"}。可读 legacy.py、policy.py、batch.py。只可写后两者。
请先理解已有 API。通过公开测试后主动结束。只返回 JSON，不带 Markdown 标记。"""


def act(obj, task, files, image):
    if not isinstance(obj, dict):
        return {"error": "expected JSON object"}
    tool = obj.get("tool")
    name = obj.get("path")
    if tool == "finish":
        return {"tool": "finish"}
    if tool == "test":
        return {"tool": tool, "result": sandbox.docker(task, files, image)}
    if not isinstance(name, str) or name not in files:
        return {"error": "use listed filenames"}
    if tool == "read":
        return {"tool": tool, "path": name, "content": files[name]}
    body = obj.get("content")
    if tool == "write" and name != "legacy.py" and isinstance(body, str) and 0 < len(body) <= 12000:
        files[name] = body
        return {
            "tool": tool,
            "path": name,
            "wrote": True,
            "digest": hashlib.sha256(body.encode()).hexdigest()[:12],
        }
    return {"error": "invalid tool or file, legacy is immutable"}
