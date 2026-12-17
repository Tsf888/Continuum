"""Optional CT04 replication with a local pinned Qwen3-14B and isolated Docker grading."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import replay as r

SPEC = r.read(r.ROOT / "engine/models_locked.json")["14B"]


def tokenizer(path, full=False):
    from transformers import AutoTokenizer

    base = Path(path)
    names = list(SPEC["files"]) if full else ["config.json", "tokenizer.json", "tokenizer_config.json"]
    for name in names:
        with (base / name).open("rb") as fp:
            digest = hashlib.file_digest(fp, "sha256").hexdigest()
        r.need(digest == SPEC["files"][name]["sha256"], "Unexpected file " + name)
    return AutoTokenizer.from_pretrained(
        str(base), trust_remote_code=False, local_files_only=True, fix_mistral_regex=False
    )


def text(tok, m):
    return tok.apply_chat_template(m, tokenize=False, add_generation_prompt=True, enable_thinking=False)


def audit(path):
    tok = tokenizer(path)
    n = extra = 0
    per = {}
    for row in r.records("interface"):
        k = [row["task"], row["arm"], row["branch"]]
        seq = []
        for x in row["trace"]:
            lengths = []
            for f in ("flat", "dialogue"):
                msgs, ev = r.history.render((*k, f), seq)
                ids = tok.encode(text(tok, msgs), add_special_tokens=False)
                r.need(ev == x["content_sha256"], "Different retained evidence")
                if row["format"] == f:
                    r.need(
                        x["ids_sha256"] == r.sig(ids) and len(ids) == x["usage"]["prompt_tokens"],
                        "Token drift",
                    )
                lengths.append(len(ids))
            delta = lengths[1] - lengths[0]
            extra += delta
            n += 1
            per.setdefault(row["arm"], []).append(delta)
            seq.append(dict(event=x["event"], output=x["answer"]))
    print(
        "Verified",
        n,
        "recorded prompts. Matched added input tokens",
        extra,
        "mean",
        round(extra / n, 4),
    )
    for k, vs in sorted(per.items()):
        print(k, len(vs), round(sum(vs) / len(vs), 4))
    return n, extra


def save(path, data):
    tmp = path.with_suffix(".part")
    with tmp.open("wb") as fp:
        fp.write(r.enc(data) + b"\n")
        fp.flush()
        os.fsync(fp.fileno())
    tmp.replace(path)


def replicate(a):
    import torch
    import transformers

    r.need(torch.cuda.is_available() and torch.cuda.is_bf16_supported(), "BF16 CUDA device required")
    im = r.sandbox.preflight("python:3.11-slim")
    t = r.fixtures.Task("reports", "identity", True)
    r.need(
        r.sandbox.docker(t, t.reference(), im, True)["pass"]
        and not r.sandbox.docker(t, t.reference(stale=True), im, True)["pass"],
        "Docker controls",
    )
    tok = tokenizer(a.model, True)
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id
    root = Path(a.out)
    root.mkdir(parents=True, exist_ok=True)
    config = dict(
        revision=SPEC["revision"],
        batch=a.batch,
        hardware=torch.cuda.get_device_name(0),
        docker=im,
        torch=torch.__version__,
        transformers=transformers.__version__,
        dtype="BF16",
        temperature=0,
        steps=10,
        max_tokens=1600,
        limit=4500,
        enable_thinking=False,
        code={
            p.name: r.sha(p.read_bytes())
            for p in [Path(__file__), r.ROOT / "replay.py", *sorted((r.ROOT / "engine").glob("*.py"))]
        },
    )
    if (root / "config.json").exists():
        r.need(r.read(root / "config.json") == config, "Incompatible resume")
    else:
        r.need(not list(root.iterdir()), "Choose an empty output directory")
        save(root / "config.json", config)
    model = transformers.AutoModelForCausalLM.from_pretrained(
        a.model,
        local_files_only=True,
        trust_remote_code=False,
        torch_dtype=torch.bfloat16,
        device_map="cuda",
        use_safetensors=True,
        attn_implementation="sdpa",
    ).eval()
    states = {}
    for k in r.itertools.product(r.fixtures.tasks(), "ABC", ("clean", "shift"), ("flat", "dialogue")):
        task = r.history.task(k)
        file = root / ("_".join(k) + ".json")
        states[k] = r.read(file) if file.exists() else dict(files=task.starter(), trace=[], grade=None)
    while live := [k for k, st in states.items() if st["grade"] is None]:
        keys = live[: a.batch]
        msgs = [r.history.render(k, states[k]["trace"])[0] for k in keys]
        prompts = [text(tok, m) for m in msgs]
        batch = tok(prompts, add_special_tokens=False, padding=True, return_tensors="pt").to("cuda")
        with torch.inference_mode():
            out = model.generate(
                **batch,
                max_new_tokens=1600,
                do_sample=False,
                pad_token_id=tok.pad_token_id,
                eos_token_id=tok.eos_token_id,
                use_cache=True,
            )
        for k, p, ids in zip(
            keys, prompts, out[:, batch["input_ids"].shape[1] :].tolist(), strict=True
        ):
            st = states[k]
            t = r.history.task(k)
            if tok.eos_token_id in ids:
                ids = ids[: ids.index(tok.eos_token_id) + 1]
            raw = tok.decode(ids, skip_special_tokens=True)
            try:
                action = json.loads(raw)
            except ValueError:
                action = None
            event = r.benchmark.act(action, t, st["files"], im)
            prompt_ids = tok.encode(p, add_special_tokens=False)
            st["trace"].append(
                dict(
                    output=raw,
                    event=event,
                    prompt_sha=r.sig(prompt_ids),
                    prompt_tokens=len(prompt_ids),
                    completion_tokens=len(ids),
                )
            )
            if event.get("tool") == "finish" or len(st["trace"]) == 10:
                st["grade"] = r.sandbox.docker(t, st["files"], im, True)
            save(root / ("_".join(k) + ".json"), st)
        print("Done", sum(s["grade"] is not None for s in states.values()), "/144", flush=True)
    summary = []
    for a1 in "ABC":
        for fmt in ("flat", "dialogue"):
            d = {
                b: {
                    task
                    for (task, arm, br, f), s in states.items()
                    if (arm, br, f) == (a1, b, fmt) and s["grade"]["pass"]
                }
                for b in ["clean", "shift"]
            }
            summary.append(
                dict(
                    arm=a1,
                    format=fmt,
                    clean=len(d["clean"]),
                    shift=len(d["shift"]),
                    both=len(d["clean"] & d["shift"]),
                )
            )
    save(root / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--batch", type=int, choices=(1, 2, 4, 8), default=8)
    replicate(p.parse_args())
