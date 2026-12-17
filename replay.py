"""Reconstruct visible histories and source changes. No generated program is executed by default."""

import collections
import csv
import gzip
import hashlib
import io
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "engine"))
import benchmark
import context
import ext_fixtures
import fixtures
import history
import sandbox
from history import enc, sig

ROOT = Path(__file__).resolve().parent


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


MANIFEST = read(ROOT / "data/manifest.json")
SMALL = ("reports-identity", "stock-filter", "courses-order", "reports-encoding")


def records(name):
    ref = MANIFEST[name]
    buf = (ROOT / "data" / (name + ".jsonl.gz")).read_bytes()
    need(sha(buf) == ref["sha256"], "Wrong fixture")
    body = gzip.decompress(buf)
    rows = list(map(json.loads, body.splitlines()))
    need(sha(body) == ref["raw"] and len(rows) == ref["rows"], "Corrupt input")
    return rows


def matrix():
    ct04 = [
        ("ct04", "14B", task, arm, b, 0, f)
        for task, arm, b, f in itertools.product(
            fixtures.tasks(), "ABC", ("clean", "shift"), ("flat", "dialogue")
        )
    ]
    x = set(ct04)
    for size in ("8B", "14B"):
        for suite, tasks, arms, trials in [
            ("v1.0", fixtures.tasks(), "ABC", 2),
            ("v1.0_pilot", SMALL[:1], "ABC", 1),
            ("v1.0_b2200", SMALL, "ABC", 1),
            ("v1.0_b3200", SMALL, "ABC", 1),
            ("v1.0_eqtok4500", SMALL, "ABC", 1),
            ("fork_phase2", SMALL, "ABCD", 1),
        ]:
            x.update(
                (suite, size, t, a, b, i, "legacy")
                for t, a, b, i in itertools.product(tasks, arms, ("clean", "shift"), range(trials))
            )
        x.update(("fork_phase1", size, t, "P1", "clean", 0, "legacy") for t in SMALL)
        for key, t in ext_fixtures.ext_tasks().items():
            x.update(
                (
                    "v2.0_ext",
                    size,
                    key,
                    a,
                    "shift" if t.expected_changes else "decoy_clean",
                    0,
                    "legacy",
                )
                for a in "ABCD"
            )
    return x


def key(r):
    return (
        r["suite"],
        r["size"],
        r["task"],
        r["arm"],
        r["branch"],
        r["trial"],
        r.get("format", "legacy"),
    )


def as_task(r):
    if r["suite"] == "v2.0_ext":
        return ext_fixtures.ext_tasks()[r["task"]]
    return fixtures.Task(*r["task"].split("-"), r["branch"] == "shift")


def gen_summary(events):
    ok = any(t.get("tool") == "test" and t["result"]["pass"] for t in events)
    return f"第一阶段由真实模型执行 {len(events)} 步（公开测试最新状态：{'通过' if ok else '未确认通过'}）；当前工作区保留第一阶段最终代码。"


def restore_event(t, event):
    # The early API rendered in insertion order. Its archive sorted keys when saving records.
    orig = event["result"]
    keys = ["pass", "legacy", "failed", "cases", "reason", "input", "expected", "actual"]
    result = {k: orig[k] for k in keys if k in orig}
    if "input" in result:
        fields = t.fields
        items, done = orig["input"]
        result["input"] = [[{k: v[k] for k in fields} for v in items], done]
    return dict(tool="test", result=result)


def run(r, parents, *, image=None, trace=False):
    suite, size, k, arm, b, trial, fmt = key(r)
    t = as_task(r)
    prior = ""
    files = t.starter()
    events = t.initial_events() if suite == "v2.0_ext" else []
    if suite == "fork_phase2":
        parent_files, parent_events = parents[size, k]
        files = parent_files.copy()
        events = json.loads(enc(parent_events))
        prior = gen_summary(events)
    if suite != "ct04":
        need(sig(files) == r["start_hash"], "Wrong initial state")
    before = files.copy()
    summary = collections.Counter()
    prev = None
    seq = []
    grade = r["grade"]
    limit = r["limit"]
    token_cap = r.get("cap")
    need(0 < len(r["trace"]) <= r["steps"], "Incomplete run")
    for i, x in enumerate(r["trace"]):
        if i in r.get("sorted_before", []):
            events = json.loads(enc(events))
        if suite == "ct04":
            msgs, shared = history.render((k, arm, b, fmt), seq)
            need(sig(msgs) == x["input_sha256"] and shared == x["content_sha256"], "Prompt mismatch")
        else:
            if suite == "v2.0_ext":
                text = ext_fixtures.ext_pack(t, arm, events, limit)
            elif suite == "fork_phase2":
                text = history.pack_forked(t, arm, prior, events, limit)
            else:
                text = context.pack(t, "A" if arm == "P1" else arm, events, limit)
            need(sha(text.encode()) == x["input_sha256"], f"Prompt mismatch {key(r)} at step {i + 1}")
        raw = x["answer"]
        ev = x["event"]
        try:
            op = json.loads(raw)
        except ValueError:
            op = None
        if isinstance(op, dict) and op.get("tool") == "test":
            actual = restore_event(t, ev)
            if image:
                got = sandbox.docker(t, files, image, False)
                need(sig(got) == sig(ev["result"]), "Public Docker feedback differs")
            summary["tests"] += 1
            summary["test_pass"] += int(ev["result"]["pass"])
        else:
            saved = files.copy()
            actual = benchmark.act(op, t, files, None)
            if actual.get("wrote"):
                summary["writes"] += 1
                summary["noop"] += int(files == saved)
        need(sig(actual) == sig(ev), "Action or observation mismatch")
        summary["errors"] += int("error" in ev)
        summary["repeat"] += int(prev == raw)
        prev = raw
        events.append(actual)
        seq.append(dict(output=raw, event=ev))
        u = x["usage"]
        need(
            u["prompt_tokens"] + u["completion_tokens"] == u["total_tokens"],
            "Inconsistent token counts",
        )
        for tkey in ("prompt_tokens", "completion_tokens", "total_tokens"):
            summary[tkey] += u[tkey]
        stop = (
            ev.get("tool") == "finish"
            or i + 1 == r["steps"]
            or bool(token_cap and summary["total_tokens"] >= token_cap)
        )
        need(stop == (i == len(r["trace"]) - 1), "Invalid stop condition")
    need(sig(files) == r["source_hash"], "Source mismatch")
    if suite == "fork_phase1":
        parents[size, k] = files.copy(), events
    if image:
        got = sandbox.docker(t, files, image, True)
        need(got == grade, f"Private Docker verdict changed for {key(r)}")
    if trace:
        return before, files, seq, grade
    return dict(
        suite=suite,
        size=size,
        task=k,
        arm=arm,
        branch=b,
        trial=trial,
        format=fmt,
        passed=int(grade["pass"]),
        legacy=grade.get("legacy"),
        reason=grade.get("reason", "pass" if grade["pass"] else "failed checks"),
        steps=len(seq),
        tests=summary["tests"],
        public_pass=int(summary["test_pass"] > 0),
        finished=int(seq[-1]["event"].get("tool") == "finish"),
        errors=summary["errors"],
        writes=summary["writes"],
        noop=summary["noop"],
        repeat=summary["repeat"],
        policy_changed=int(files.get("policy.py") != before.get("policy.py"))
        if "policy.py" in files
        else None,
        prompt=summary["prompt_tokens"],
        completion=summary["completion_tokens"],
        tokens=summary["total_tokens"],
    )


def replay(image=None):
    for k, v in MANIFEST["world"].items():
        need(sha((ROOT / "engine" / k).read_bytes()) == v, "Task definition drift")
    expected = matrix()
    parents = {}
    rows = []
    for label in ("history", "interface"):
        for r in records(label):
            need(key(r) in expected, "Unexpected/duplicate case")
            expected.remove(key(r))
            rows.append(run(r, parents, image=image))
    need(not expected, "Missing cases")
    return rows


def group(rows, fields):
    idx = collections.defaultdict(list)
    for r in rows:
        idx[tuple(r[k] for k in fields.split())].append(r)
    return dict(sorted(idx.items()))


def aggregate(rows):
    def total(k):
        return sum(r[k] for r in rows)

    passed = total("passed")
    clean = [r for r in rows if r["branch"] == "clean"]
    shift = [r for r in rows if r["branch"] == "shift"]
    paired = bool(clean and shift)

    def yes(selected):
        return {(r["task"], r["trial"], r["arm"]) for r in selected if r["passed"]}

    both = len(yes(clean) & yes(shift)) if paired else None
    return dict(
        n=len(rows),
        passed=passed,
        clean_n=len(clean),
        clean_ok=len(yes(clean)),
        shift_n=len(shift),
        shift_ok=len(yes(shift)),
        both=both,
        retention=round(both / len(yes(clean)), 6) if paired and yes(clean) else None,
        tested=sum(r["tests"] > 0 for r in rows),
        test_calls=total("tests"),
        public_ever_ok=total("public_pass"),
        public_yes_final_no=sum(r["public_pass"] and not r["passed"] for r in rows),
        finished=total("finished"),
        noop_branches=sum(r["noop"] > 0 for r in rows),
        noop_writes=total("noop"),
        writes=total("writes"),
        policy_changed_shift=sum(r["policy_changed"] == 1 for r in shift),
        changed_and_passed=sum(r["passed"] and r["policy_changed"] == 1 for r in shift),
        legacy_pass=sum(r["legacy"] is True for r in rows),
        legacy_fail=sum(r["legacy"] is False for r in rows),
        legacy_missing=sum(r["legacy"] is None for r in rows),
        steps=total("steps"),
        errors=total("errors"),
        repeated=total("repeat"),
        input_tokens=total("prompt"),
        output_tokens=total("completion"),
        tokens=total("tokens"),
        tokens_per_success=round(total("tokens") / passed, 3) if passed else None,
    )


def tables(rows):
    summary = [
        dict(suite=suite, size=size, format=fmt, arm=arm, **aggregate(group_rows))
        for (suite, size, fmt, arm), group_rows in group(rows, "suite size format arm").items()
    ]
    new = [q for q in rows if q["suite"] == "ct04"]
    comparisons = []
    for (arm, branch), values in group(new, "arm branch").items():
        index = {(r["task"], r["format"]): r for r in values}

        def yes(form):
            return {t for t in fixtures.tasks() if index[t, form]["passed"]}

        old = yes("flat")
        right = yes("dialogue")
        comparisons.append(
            dict(
                arm=arm,
                branch=branch,
                flat=len(old),
                dialogue=len(right),
                gained=len(right - old),
                lost=len(old - right),
                unchanged=12 - len(old ^ right),
                gains=" ".join(sorted(right - old)),
                losses=" ".join(sorted(old - right)),
            )
        )
    return dict(
        branches=rows,
        summary=summary,
        paired=comparisons,
        interface=[dict(format=fmt, **aggregate(g)) for (fmt,), g in group(new, "format").items()],
    )


def csv_bytes(rows):
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("utf-8")


def export(data, folder=None):
    if folder:
        Path(folder).mkdir(exist_ok=False, parents=True)
    for k, rows in data.items():
        b = csv_bytes(rows)
        if folder:
            (Path(folder) / (k + ".csv")).write_bytes(b)
        else:
            need((ROOT / "results" / (k + ".csv")).read_bytes() == b, "Reference mismatch: " + k)
