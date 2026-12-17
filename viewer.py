from pathlib import Path

import replay as r


def html(payload, destination):
    import json

    raw = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    page = (r.ROOT / "assets/view.html").read_text(encoding="utf-8").replace("@@DATA@@", raw)
    f = Path(destination)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("xb") as fp:
        fp.write(page.encode("utf-8"))
    print(f)


def build(destination):
    data = {}
    for x in r.records("interface"):
        key = x["task"] + "/" + x["arm"] + "/" + x["branch"]
        initial, files, seq, grade = r.run(x, {}, trace=True)
        c = data.setdefault(
            key,
            dict(
                task=x["task"],
                arm=x["arm"],
                branch=x["branch"],
                change=r.as_task(x).update(),
                init=initial,
            ),
        )
        rec = r.run(x, {})
        c[x["format"]] = dict(steps=seq, grade=grade, stats=rec, files=files)
    r.need(len(data) == 72, "Incomplete viewer")
    html(dict(cases=data, summary=r.tables(r.replay())["interface"]), destination)
