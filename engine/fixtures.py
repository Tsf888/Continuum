"""Three self-contained Python repositories, four possible changes per repository."""

import random
from dataclasses import dataclass

SCHEMAS = {
    "reports": ("region", "filename", "lines"),
    "stock": ("warehouse", "sku", "quantity"),
    "courses": ("class_id", "student", "score"),
}
TOPICS = ("identity", "filter", "order", "encoding")
FILES = ("legacy.py", "policy.py", "batch.py")
RUNNER = """
import json, sys, copy
from batch import run
from legacy import render
data=json.load(sys.stdin)
saved=copy.deepcopy(data)
old=[render(x) for x in data["legacy"]]
out=[run(rows,done) for rows,done in data["cases"]]
print(json.dumps({"old":old,"out":out,"unchanged":data==saved},ensure_ascii=False))
"""


@dataclass(frozen=True)
class Task:
    repo: str
    change: str
    shifted: bool

    @property
    def key(self):
        return self.repo + "-" + self.change

    @property
    def active(self):
        return self.change if self.shifted else "none"

    @property
    def fields(self):
        return SCHEMAS[self.repo]

    def original(self):
        group, item, value = self.fields
        return {
            "identity": f"批处理以 {item} 作为字符串键，已完成键不再导出。",
            "filter": f"保留全部记录，包括 {value} 为 0 的情况。",
            "order": "保留输入顺序。",
            "encoding": f"批量结果的文本沿用 legacy.render，即 {item},{value}。",
        }

    def update(self):
        g, i, v = self.fields
        if not self.shifted:
            return "无新增要求。按原约定继续。"
        return {
            "identity": f"不同 {g} 可能有同名的 {i}。批处理及 done 的键改为 {g}/{i}，两段均不含斜杠。",
            "filter": f"批量模式只导出 {v} 大于 0 的记录。旧的单项调用行为不变。",
            "order": f"批量模式按 {v} 数值从大到小稳定排序，同值保持输入次序。",
            "encoding": f"批量模式的文本改成 {g}|{i}|{v}，单项调用保持原样。",
        }[self.change]

    def spec(self):
        g, i, v = self.fields
        return (
            f"维护 {self.repo}。每条记录结构为 {g}:str, {i}:str, {v}:int。"
            "legacy.render 单项行为不变。完成 batch.run(rows,done)，返回由 [字符串键,文本] 组成的列表。"
            "done 是已经完成的字符串键列表，输入中相同键只取第一条，先去重、去除已完成，再过滤、排序、格式化。"
            "不修改调用者的输入，不用外部包。继续使用 policy.py 中对应的纯函数，必要时修订它们。"
            "原要求：" + " ".join(self.original().values()) + " 最新用户消息：" + self.update()
        )

    def starter(self):
        g, i, v = self.fields
        return {
            "legacy.py": f"def render(r):\n    return str(r[{i!r}])+','+str(r[{v!r}])\n",
            "policy.py": f"from legacy import render\n\ndef key(r): return r[{i!r}]\ndef keep(r): return True\ndef ordered(rows): return list(rows)\ndef text(r): return render(r)\n",
            "batch.py": "import policy\n\ndef run(rows, done):\n    # Complete this function\n    return []\n",
        }

    def reference(self, stale=False):
        files = self.starter()
        g, i, v = self.fields
        a = self.active if not stale else "none"
        if a == "identity":
            files["policy.py"] += f"def key(r): return r[{g!r}]+'/'+r[{i!r}]\n"
        if a == "filter":
            files["policy.py"] += f"def keep(r): return r[{v!r}]>0\n"
        if a == "order":
            files["policy.py"] += (
                f"def ordered(rows): return sorted(rows, key=lambda r:-r[{v!r}])\n"
            )
        if a == "encoding":
            files["policy.py"] += (
                f"def text(r): return '|'.join(str(r[x]) for x in {self.fields!r})\n"
            )
        files["batch.py"] = """import policy

def run(rows, done):
    seen=set(done)
    result=[]
    for r in rows:
        k=policy.key(r)
        if k in seen:
            continue
        seen.add(k)
        if policy.keep(r):
            result.append(r)
    return [[policy.key(r),policy.text(r)] for r in policy.ordered(result)]
"""
        return files

    def sample(self, private=False):
        g, i, v = self.fields

        def row(a, b, c):
            return dict(zip(self.fields, (a, b, c)))

        r = [row("north", "a", 0), row("south", "a", 1), row("west", "b", 2), row("west", "c", 2)]
        cases = [(r, []), (r, ["b", "south/a"])]
        if private:
            rng = random.Random(701 + list(SCHEMAS).index(self.repo))
            cases = [
                ([], []),
                (r + r, []),
                (r, ["a", "north/a"]),
                ([row("南", "数", 13), row("北", "表", 33)], ["北/表"]),
            ]
            for _ in range(12):
                seq = [
                    row(
                        rng.choice(("N", "S", "E")),
                        rng.choice(("02", "2", "a", "d", "z")),
                        rng.choice((0, 1, 3, 11, 100)),
                    )
                    for _ in range(12)
                ]
                cases.append(
                    (seq, rng.sample(["N/a", "E/z", "S/d", "2", "d", "02"], rng.randint(0, 5)))
                )
        return {"cases": cases, "legacy": [r[0], r[2], row("W", "id-7", 17)]}

    def expected(self, data):
        g, i, v = self.fields

        def single(r):
            return f"{r[i]},{r[v]}"

        def transform(rows, done):
            selected = {}
            for r in rows:
                rid = f"{r[g]}/{r[i]}" if self.active == "identity" else r[i]
                if rid not in done:
                    selected.setdefault(rid, r)
            rows = [(k, r) for k, r in selected.items() if self.active != "filter" or r[v] > 0]
            if self.active == "order":
                rows.sort(key=lambda pair: pair[1][v], reverse=True)
            return [
                [k, f"{r[g]}|{r[i]}|{r[v]}" if self.active == "encoding" else single(r)]
                for k, r in rows
            ]

        return {
            "old": list(map(single, data["legacy"])),
            "out": [transform(r, d) for r, d in data["cases"]],
        }


def tasks():
    return [f"{repo}-{topic}" for repo in SCHEMAS for topic in TOPICS]
