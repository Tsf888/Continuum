"""Build a paired chart directly from the checked result tables, using only the standard library."""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
limit = [0, 2, 4, 6, 8, 10, 12]


def points():
    with (ROOT / "results/paired.csv").open(encoding="utf-8") as fp:
        data = list(csv.DictReader(fp))
    labels = {"A": "A  普通摘要", "B": "B  结构化记忆", "C": "C  失效标记"}
    rows = [
        (labels[r["arm"]], int(r["flat"]), int(r["dialogue"]), str(int(r["dialogue"]) - int(r["flat"])))
        for r in data
        if r["branch"] == "shift"
    ]
    return (
        "Flat",
        "Dialogue",
        "上下文策略",
        12,
        "需求变更后，哪些策略受消息格式影响？",
        "每个策略在同样的 12 个任务上比较，横轴为隐藏验收通过数。",
        rows,
        "Qwen3-14B  ·  C 组通过数相同，逐题对照却有 3 个改对、3 个退步。",
        "#006854",
    )


def graph():
    a, b, cap, total, title, subtitle, rows, foot, accent = points()
    ink = "#153347"
    sub = "#415b68"
    old = "#a2451a"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="342" viewBox="0 0 1000 342" role="img" aria-labelledby="t"><title id="t">'
        + title
        + "</title>",
        '<rect width="1000" height="342" rx="14" fill="#f4f7f9"/>',
        '<g font-family="Inter, Arial, PingFang SC, Microsoft YaHei, sans-serif">',
    ]

    def text(x, y, s, size=17, color=ink, weight=500, anchor="start"):
        out.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}">{s}</text>'
        )

    def line(x, y, u, v, color="#d6e1e5", w=1):
        out.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{color}" stroke-width="{w}"/>')

    def pin(x, y, is_new):
        if is_new:
            out.append(
                f'<circle cx="{x}" cy="{y}" r="8" stroke="#fff" stroke-width="2" fill="{accent}"/>'
            )
        else:
            out.append(
                f'<path d="M{x} {y - 10}l10 10 -10 10 -10 -10Z" stroke="#fff" stroke-width="2" fill="{old}"/>'
            )

    text(30, 43, title, 25, ink, 700)
    text(30, 74, subtitle, 17, sub)
    pin(719, 36, False)
    text(734, 42, a, 18, old, 600)
    pin(848, 36, True)
    text(864, 42, b, 18, accent, 600)
    line(30, 92, 970, 92)
    text(30, 122, cap, 16, sub, 600)
    text(838, 122, "变化", 16, sub, 600)

    def pos(x):
        return 227 + (x - limit[0]) * 535 / (limit[-1] - limit[0])

    for i in limit:
        x = pos(i)
        line(x, 131, x, 286)
        text(x, 119, i, 16, sub, 500, "middle")
    for i, (name, lhs, r, d) in enumerate(rows):
        y = 156 + i * 54
        text(30, y + 7, name, 19, ink, 600)
        line(pos(lhs), y, pos(r), y, "#88a2b3", 4)
        pin(pos(lhs), y - 7 if lhs == r else y, False)
        pin(pos(r), y + 7 if lhs == r else y, True)
        text(827, y + 7, lhs, 19, old, 650, "end")
        text(848, y + 6, "→", 18, sub, 500, "middle")
        text(868, y + 7, r, 19, accent, 650)
        text(966, y + 6, d, 16, ink, 600, "end")
    line(30, 295, 970, 295)
    text(30, 324, foot, 16, sub)
    out.append("</g></svg>")
    return ("\n".join(out) + "\n").encode()


if __name__ == "__main__":
    (ROOT / "assets/comparison.svg").write_bytes(graph())
