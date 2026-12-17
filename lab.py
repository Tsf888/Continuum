"""History and interface replay. The default checks never execute generated programs."""

import argparse
import difflib
import json
from pathlib import Path

import replay as r


def examples(task, arm, branch):
    return {
        row["format"]: row
        for row in r.records("interface")
        if (row["task"], row["arm"], row["branch"]) == (task, arm, branch)
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="action", required=True)
    cmd.add_parser("verify")
    cmd.add_parser("diagnose", help="Two isolated Docker tests on copies of the sorting case")
    cmd.add_parser("replay").add_argument("--out", required=True)
    cmd.add_parser("viewer").add_argument("--out", required=True)
    cmd.add_parser("tokens").add_argument("--tokenizer", required=True)
    check = cmd.add_parser("regrade", help="Explicit Docker-only regrade of final programs")
    check.add_argument("--suite", choices=["ct04", "all"], default="ct04")
    check.add_argument("--out", required=True)
    demo = cmd.add_parser("demo")
    demo.add_argument("--task", choices=r.fixtures.tasks(), default="stock-order")
    demo.add_argument("--arm", choices=["A", "B", "C"], default="C")
    demo.add_argument("--branch", choices=["clean", "shift"], default="shift")
    a = p.parse_args()
    if a.action == "demo":
        group = examples(a.task, a.arm, a.branch)
        files = {}
        for f in ["flat", "dialogue"]:
            v = group[f]
            _, files[f], seq, grade = r.run(v, {}, trace=True)
            print(f, grade)
            for i, x in enumerate(seq, 1):
                y = x["event"]
                print(i, y.get("tool", "error"), y.get("path", ""), y.get("result", {}).get("pass", ""))
        for k in sorted(files["flat"]):
            print(
                "".join(
                    difflib.unified_diff(
                        *(files[f][k].splitlines(keepends=True) for f in ("flat", "dialogue")),
                        fromfile="flat/" + k,
                        tofile="dialogue/" + k,
                    )
                )
            )
    elif a.action == "viewer":
        from viewer import build

        build(a.out)
    elif a.action == "tokens":
        from inference import audit

        audit(a.tokenizer)
    elif a.action == "diagnose":
        image = r.sandbox.preflight("python:3.11-slim")
        r.need(image == r.MANIFEST["image"], "Unexpected Docker image")
        rec = examples("stock-order", "C", "shift")["dialogue"]
        _, raw, _, grade = r.run(rec, {}, trace=True)
        body = raw["batch.py"]
        r.need(body.count(", id(row)") == 1, "The case changed")
        revised = dict(raw, **{"batch.py": body.replace(", id(row)", ", 0")})
        print("Archived grade", grade)
        for tag, files in [("original", raw), ("constant tie-breaker", revised)]:
            print(tag, r.sandbox.docker(r.as_task(rec), files, image, True))
    elif a.action == "regrade":
        image = r.sandbox.preflight("python:3.11-slim")
        out = Path(a.out)
        r.need(not out.exists(), "Choose an unused output path")
        out.parent.mkdir(parents=True, exist_ok=True)
        r.need(image == r.MANIFEST["image"], "Unexpected image ID. See docs/reproduction.md")
        parents = {}
        n = mismatch = 0
        with out.open("x", encoding="utf-8") as fp:
            for label in ("history", "interface") if a.suite == "all" else ("interface",):
                for row in r.records(label):
                    _, files, _, grade = r.run(row, parents, trace=True)
                    current = r.sandbox.docker(r.as_task(row), files, image, True)
                    fp.write(
                        json.dumps(
                            dict(key=r.key(row), saved=grade, actual=current), ensure_ascii=False
                        )
                        + "\n"
                    )
                    fp.flush()
                    n += 1
                    mismatch += int(grade["pass"] != current["pass"])
        print("Docker regrades", n, "pass/fail discrepancies", mismatch)
        r.need(mismatch == 0, "Review discrepancies and preserve the original results")
    else:
        data = r.tables(r.replay())
        r.export(data, getattr(a, "out", None))
        print("Verified 580 historical branches and 144 interface branches, 6,666 steps.")
        for x in data["interface"]:
            print(
                f"{x['format']}: clean {x['clean_ok']}/36, shifted {x['shift_ok']}/36, both {x['both']}/36"
            )


if __name__ == "__main__":
    main()
