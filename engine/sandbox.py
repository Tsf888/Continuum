"""Execute generated code only in a disposable, network-disabled container."""
import json
import subprocess
import tempfile
import sys
import shutil
from pathlib import Path
from fixtures import FILES, RUNNER


class EnvironmentError(RuntimeError):
    pass


def grade(task, private, stdout):
    try:
        got = json.loads(stdout)
    except (ValueError, TypeError):
        return {"pass": False, "reason": "output not JSON"}
    if not isinstance(got, dict):
        return {"pass": False, "reason": "expected object"}
    exp = task.expected(task.sample(private))
    old = got.get("old") == exp["old"] and got.get("unchanged") is True
    out = got.get("out")
    if not isinstance(out, list) or len(out) != len(exp["out"]):
        return {"pass": False, "legacy": old, "reason": "invalid length"}
    wrong = [j for j, r in enumerate(out) if r != exp["out"][j]]
    info = {"pass": old and not wrong, "legacy": old, "failed": len(wrong), "cases": len(out)}
    if wrong and not private:
        k = wrong[0]
        info.update(
            input=task.sample()["cases"][k], expected=exp["out"][k], actual=str(out[k])[:700]
        )
    return info


def preflight(image):
    if not shutil.which("docker"):
        raise EnvironmentError("Docker CLI missing")
    p = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        timeout=15,
        capture_output=True,
        text=True, encoding="utf8", errors="replace",
    )
    if p.returncode:
        raise EnvironmentError("Start Docker and fetch the configured Python image first.")
    return p.stdout.strip()


def docker(task, files, image, private=False):
    if set(files) != set(getattr(task, "file_names", FILES)):
        raise ValueError("invalid task files")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        for name, body in {**files, "check.py": getattr(task,"runner_code",RUNNER)}.items():
            path = root / name
            path.write_text(body, encoding="utf8")
            path.chmod(0o444)
        # Keep private expected outputs on the host. No project or personal files are mounted.
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cpus=1",
            "--memory=256m",
            "--pids-limit=32",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--log-driver=none",
            "--mount",
            f"type=bind,source={tmp},target=/job,readonly",
            "--workdir=/job",
            image,
            "timeout",
            "-k",
            "1",
            "10",
            "python",
            "-B",
            "-S",
            "check.py",
        ]
        try:
            p = subprocess.run(
                cmd,
                input=json.dumps(task.sample(private)),
                text=True, encoding="utf8", errors="replace",
                capture_output=True,
                timeout=18,
            )
        except subprocess.TimeoutExpired:
            return {"pass": False, "reason": "test timeout"}
        if p.returncode in (125, 126, 127):
            raise EnvironmentError("Container start failed: " + p.stderr[:220])
        if p.returncode:
            return {"pass": False, "reason": "runtime error" if private else p.stderr[-800:]}
        return grade(task, private, p.stdout)
