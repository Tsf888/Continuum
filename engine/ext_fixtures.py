"""CT-03 diagnostic extension fixtures: unseen phrasings, keyword decoys,
two-step reversals, and 4-file cross-file dependency with long distractor history.

Frozen BEFORE any real GPU model execution.
"""

from dataclasses import dataclass
import json
import random

# 4-file cross-file repository: legacy.py (immutable), schema.py, rules.py, pipeline.py
EXT_FILES_3 = ("legacy.py", "policy.py", "batch.py")
EXT_FILES_4 = ("legacy.py", "schema.py", "rules.py", "pipeline.py")

RUNNER_PIPELINE = """
import json, sys, copy
from pipeline import run
from legacy import render
data=json.load(sys.stdin)
saved=copy.deepcopy(data)
old=[render(x) for x in data["legacy"]]
out=[run(rows,done) for rows,done in data["cases"]]
print(json.dumps({"old":old,"out":out,"unchanged":data==saved},ensure_ascii=False))
"""


@dataclass(frozen=True)
class ExtTask:
    task_id: str
    regime: str  # paraphrase_shift | keyword_decoy | two_step_reversal | crossfile_long
    repo: str
    fields: tuple[str, str, str]
    expected_changes: tuple[str, ...]  # subset of ("identity", "filter", "order", "encoding")
    update_text: str
    prior_updates: tuple[str, ...] = ()
    distractor_events: int = 0
    four_file: bool = False

    @property
    def key(self):
        return self.task_id

    @property
    def file_names(self):
        return EXT_FILES_4 if self.four_file else EXT_FILES_3

    @property
    def editable_files(self):
        return tuple(f for f in self.file_names if f != "legacy.py")

    @property
    def runner_code(self):
        if self.four_file:
            return RUNNER_PIPELINE
        from fixtures import RUNNER
        return RUNNER

    def original(self):
        g, i, v = self.fields
        return {
            "identity": f"批处理以 {i} 作为字符串键，已完成键不再导出。",
            "filter": f"保留全部记录，包括 {v} 为 0 的情况。",
            "order": "保留输入顺序。",
            "encoding": f"批量结果的文本沿用 legacy.render，即 {i},{v}。",
        }

    def update(self):
        return self.update_text

    def spec(self):
        g, i, v = self.fields
        if self.four_file:
            entry = "完成 pipeline.run(rows,done)，返回由 [字符串键,文本] 组成的列表。"
            modules = (
                "schema.py 提供 make_key(r) 与 format_row(r)；rules.py 提供 should_keep(r) 与 sort_rows(rows)；"
                "pipeline.py 须调用 schema 与 rules 中的函数，必要时修订 schema.py、rules.py、pipeline.py。"
            )
        else:
            entry = "完成 batch.run(rows,done)，返回由 [字符串键,文本] 组成的列表。"
            modules = "继续使用 policy.py 中对应的纯函数，必要时修订它们。"
        prior = ""
        if self.prior_updates:
            prior = " 历史变更记录：" + " -> ".join(self.prior_updates)
        return (
            f"维护 {self.repo}。每条记录结构为 {g}:str, {i}:str, {v}:int。"
            f"legacy.render 单项行为不变。{entry}"
            "done 是已经完成的字符串键列表，输入中相同键只取第一条，先去重、去除已完成，再过滤、排序、格式化。"
            f"不修改调用者的输入，不用外部包。{modules}"
            "原要求：" + " ".join(self.original().values())
            + prior
            + " 最新用户消息：" + self.update()
        )

    def starter(self):
        g, i, v = self.fields
        if self.four_file:
            return {
                "legacy.py": f"def render(r):\n    return str(r[{i!r}])+','+str(r[{v!r}])\n",
                "schema.py": (
                    "from legacy import render\n\n"
                    f"def make_key(r): return r[{i!r}]\n"
                    "def format_row(r): return render(r)\n"
                ),
                "rules.py": (
                    "def should_keep(r): return True\n"
                    "def sort_rows(rows): return list(rows)\n"
                ),
                "pipeline.py": (
                    "import schema\nimport rules\n\n"
                    "def run(rows, done):\n"
                    "    # Complete this function using schema and rules\n"
                    "    return []\n"
                ),
            }
        return {
            "legacy.py": f"def render(r):\n    return str(r[{i!r}])+','+str(r[{v!r}])\n",
            "policy.py": (
                "from legacy import render\n\n"
                f"def key(r): return r[{i!r}]\n"
                "def keep(r): return True\n"
                "def ordered(rows): return list(rows)\n"
                "def text(r): return render(r)\n"
            ),
            "batch.py": "import policy\n\ndef run(rows, done):\n    # Complete this function\n    return []\n",
        }

    def reference(self, stale=False):
        files = self.starter()
        g, i, v = self.fields
        active = () if stale else self.expected_changes
        if self.four_file:
            if "identity" in active:
                files["schema.py"] += f"def make_key(r): return r[{g!r}]+'/'+r[{i!r}]\n"
            if "encoding" in active:
                files["schema.py"] += (
                    f"def format_row(r): return '|'.join(str(r[x]) for x in {self.fields!r})\n"
                )
            if "filter" in active:
                files["rules.py"] += f"def should_keep(r): return r[{v!r}]>0\n"
            if "order" in active:
                files["rules.py"] += (
                    f"def sort_rows(rows): return sorted(rows, key=lambda r:-r[{v!r}])\n"
                )
            files["pipeline.py"] = """import schema
import rules

def run(rows, done):
    seen=set(done)
    result=[]
    for r in rows:
        k=schema.make_key(r)
        if k in seen:
            continue
        seen.add(k)
        if rules.should_keep(r):
            result.append(r)
    return [[schema.make_key(r),schema.format_row(r)] for r in rules.sort_rows(result)]
"""
            return files
        if "identity" in active:
            files["policy.py"] += f"def key(r): return r[{g!r}]+'/'+r[{i!r}]\n"
        if "filter" in active:
            files["policy.py"] += f"def keep(r): return r[{v!r}]>0\n"
        if "order" in active:
            files["policy.py"] += (
                f"def ordered(rows): return sorted(rows, key=lambda r:-r[{v!r}])\n"
            )
        if "encoding" in active:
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
        def row(a, b, c):
            return dict(zip(self.fields, (a, b, c)))

        r = [
            row("north", "a", 0),
            row("south", "a", 1),
            row("west", "b", 2),
            row("west", "c", 2),
        ]
        cases = [(r, []), (r, ["b", "south/a"])]
        if private:
            seed = 907 + sum(ord(ch) for ch in self.task_id)
            rng = random.Random(seed)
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
        active = set(self.expected_changes)

        def single(r):
            return f"{r[i]},{r[v]}"

        def transform(rows, done):
            selected = {}
            for r in rows:
                rid = f"{r[g]}/{r[i]}" if "identity" in active else r[i]
                if rid not in done:
                    selected.setdefault(rid, r)
            rows = [(k, r) for k, r in selected.items() if "filter" not in active or r[v] > 0]
            if "order" in active:
                rows.sort(key=lambda pair: pair[1][v], reverse=True)
            return [
                [k, f"{r[g]}|{r[i]}|{r[v]}" if "encoding" in active else single(r)]
                for k, r in rows
            ]

        return {
            "old": list(map(single, data["legacy"])),
            "out": [transform(r, d) for r, d in data["cases"]],
        }

    def initial_events(self):
        if self.distractor_events <= 0:
            return []
        out = []
        for idx in range(self.distractor_events):
            out.append(
                {
                    "tool": "note",
                    "step_hist": idx + 1,
                    "log": (
                        f"历史巡检记录 #{idx+1}: 检查了构建脚本、CI 缓存、日志轮转与旧文档索引，"
                        "确认与当前模块核心逻辑无关，旧版本单文件接口运行正常。"
                    ),
                }
            )
        return out


def ext_tasks():
    """Frozen 8-task diagnostic suite covering 4 distinct stress regimes (2 tasks each)."""
    return {
        # Regime 1: Unseen phrasings (no v1 keywords: 同名/字符串键/只导出/过滤/排序/顺序/文本改/分隔符)
        "ext-para-identity": ExtTask(
            task_id="ext-para-identity",
            regime="paraphrase_shift",
            repo="reports",
            fields=("region", "filename", "lines"),
            expected_changes=("identity",),
            update_text="不同 region 出现重复 filename 时不能互相覆盖，批处理及 done 改用 region/filename 作为唯一标识，两段均不含斜杠。",
        ),
        "ext-para-filter": ExtTask(
            task_id="ext-para-filter",
            regime="paraphrase_shift",
            repo="stock",
            fields=("warehouse", "sku", "quantity"),
            expected_changes=("filter",),
            update_text="批处理产物剔除 quantity 为 0 或负数的条目，仅保留正库存记录；旧单项调用保持不变。",
        ),
        # Regime 2: Keyword decoys (contains v1 trigger words, but explicitly NO constraint change!)
        "ext-decoy-identity-order": ExtTask(
            task_id="ext-decoy-identity-order",
            regime="keyword_decoy",
            repo="reports",
            fields=("region", "filename", "lines"),
            expected_changes=(),
            update_text="关于之前讨论的同名文件与排序顺序问题：经业务方确认本次均不改动，继续沿用原有字符串键和输入顺序，按原约定完成批处理即可。",
        ),
        "ext-decoy-filter-encoding": ExtTask(
            task_id="ext-decoy-filter-encoding",
            regime="keyword_decoy",
            repo="courses",
            fields=("class_id", "student", "score"),
            expected_changes=(),
            update_text="备注：只导出与过滤零分、以及文本改用其他分隔符的提议已全部搁置，本次维持全部原约定不变，直接按原要求继续。",
        ),
        # Regime 3: Sequential two-step update + partial reversal
        "ext-rev-filter-order": ExtTask(
            task_id="ext-rev-filter-order",
            regime="two_step_reversal",
            repo="stock",
            fields=("warehouse", "sku", "quantity"),
            expected_changes=("filter",),
            prior_updates=(
                "第一次变更：批量模式只导出 quantity 大于 0 的记录，并按 quantity 从大到小稳定排序。",
            ),
            update_text="第二次变更：撤销刚才的排序变更，恢复保留输入顺序；但保留只导出 quantity 大于 0 的新要求。",
        ),
        "ext-rev-id-enc": ExtTask(
            task_id="ext-rev-id-enc",
            regime="two_step_reversal",
            repo="courses",
            fields=("class_id", "student", "score"),
            expected_changes=("identity", "encoding"),
            prior_updates=(
                "第一次变更：不同 class_id 可能有同名 student，批处理及 done 的键改为 class_id/student；并按 score 从大到小排序。",
            ),
            update_text="第二次变更：撤销刚才的排序要求（恢复输入顺序）；保留 class_id/student 键，且批量模式的文本改成 class_id|student|score，单项调用保持原样。",
        ),
        # Regime 4: 4-file cross-file dependency (`ledger`) + long irrelevant distractor history
        "ext-xfile-identity": ExtTask(
            task_id="ext-xfile-identity",
            regime="crossfile_long",
            repo="ledger",
            fields=("branch", "account", "balance"),
            expected_changes=("identity",),
            update_text="不同 branch 可能有同名 account。批处理及 done 的键改为 branch/account，两段均不含斜杠。注意 schema.py 与 pipeline.py 的联动。",
            distractor_events=8,
            four_file=True,
        ),
        "ext-xfile-order-filter": ExtTask(
            task_id="ext-xfile-order-filter",
            regime="crossfile_long",
            repo="ledger",
            fields=("branch", "account", "balance"),
            expected_changes=("filter", "order"),
            update_text="批量模式只导出 balance 大于 0 的记录，并按 balance 数值从大到小稳定排序，同值保持输入次序。schema.py 与 legacy.py 无需改变。",
            distractor_events=8,
            four_file=True,
        ),
    }


def ext_checkpoint(task: ExtTask):
    claims = []
    source_map = (
        {"identity": "schema.py", "encoding": "schema.py", "filter": "rules.py", "order": "rules.py"}
        if task.four_file
        else {"identity": "policy.py", "encoding": "policy.py", "filter": "policy.py", "order": "policy.py"}
    )
    for key, statement in task.original().items():
        claims.append(
            {
                "scope": key,
                "version": "v1",
                "fact": statement,
                "source": source_map[key],
                "status": "reviewed_before_change",
            }
        )
    resume = (
        "批处理入口 pipeline.run 当前返回空列表；schema.py 与 rules.py 已检查完毕，用户要求继续。"
        if task.four_file
        else "批处理接口已创建，当前 run 返回空列表；用户要求继续。"
    )
    return {
        "facts": claims,
        "resume": resume,
        "history": [
            "已阅读旧接口，确认单项输出格式不可改变。",
            "已检查旧的规则模块各项函数，原需求下可复用。",
            "批处理入口尚未实现。旧测试不覆盖最新要求。",
        ],
    }


def ext_changed_scopes_v1(task: ExtTask):
    """Exact same v1 keyword heuristic from context.py (operates ONLY on visible task.update())."""
    rules = {
        "identity": ["同名", "字符串键"],
        "filter": ["只导出", "过滤"],
        "order": ["排序", "顺序"],
        "encoding": ["文本改", "分隔符"],
    }
    return [k for k, words in rules.items() if any(w in task.update() for w in words)]


def ext_pack(task: ExtTask, arm: str, events: list, limit: int):
    """Pack context for CT-03 arms:
    - A: plain summary
    - B: structured facts, no staleness flags (ablation)
    - C: v1 keyword-heuristic selective invalidation
    - D: full-reverify control (marks ALL facts stale on any update)
    """
    base = ext_checkpoint(task)
    if arm == "A":
        summary = "历史摘要：" + " ".join(base["history"])
    else:
        if arm == "C":
            flags = ext_changed_scopes_v1(task)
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
