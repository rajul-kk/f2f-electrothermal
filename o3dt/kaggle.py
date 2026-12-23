"""Kaggle jobs: build a kernel folder for a flow runner, push it, poll it, download it, and check the download.

A kernel runs the runner unchanged (embedded as text, run with bash) with its sidecar files beside it; every file's
sha256 goes in the notebook and in launch.json, so what ran is exactly the reviewed bytes. The CLI runs through WSL
on Windows (`~/kgl/bin/kaggle`) and natively elsewhere; the token is in ~/.kaggle/access_token.
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

OWNER = "rajulkabir"
S1_BUILD = "open3d-rs-s1-build"          # the S1 toolchain build every flow runner restores
PINNED = re.compile(r"'([0-9a-f]{64})  ([\w.]+)'")   # sidecar hashes a runner checks on Kaggle
SUM_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")    # one sha256sum output line
TOKEN = Path.home() / ".kaggle" / "access_token"
DONE = ("COMPLETE", "ERROR", "CANCEL")


def script_text(path):
    """The file as committed (CRLF undone, as `.gitattributes` keeps it LF) and its sha256."""
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return data.decode("utf-8"), hashlib.sha256(data).hexdigest()


def notebook(script_name, text, sha, libs=(), env=None, notes="record"):
    """The notebook that writes the runner and libs [(name, text, sha)] to /kaggle/working, records their hashes in
    <notes>/script.sha256, runs the runner and keeps its exit code in <notes>/notebook_exit_code.txt."""
    files = {script_name: text, **{n: t for n, t, _ in libs}}
    hashes = "".join(f"{h}  {n}\n" for n, h in [(script_name, sha)] + [(n, h) for n, _, h in libs])
    code = (f"import os, pathlib, subprocess\n"
            f"os.environ.update({dict(env or {})!r})\n"
            f"FILES = {files!r}\n"
            f"for name, body in FILES.items():\n"
            f"    pathlib.Path('/kaggle/working', name).write_text(body)\n"
            f"p = pathlib.Path('/kaggle/working/{script_name}')\n"
            f"pathlib.Path('/kaggle/working/{notes}').mkdir(parents=True, exist_ok=True)\n"
            f"pathlib.Path('/kaggle/working/{notes}/script.sha256').write_text({hashes!r})\n"
            f"print('script sha256 {sha}')\n"
            f"rc = subprocess.run(['bash', str(p)]).returncode\n"
            f"pathlib.Path('/kaggle/working/{notes}/notebook_exit_code.txt').write_text(f'{{rc}}\\n')\n"
            f"print('exit code', rc)\n"
            f"if rc:\n"
            f"    raise SystemExit(f'{script_name} exited {{rc}}')\n")
    compile(code, script_name, "exec")
    # the markdown text is kept as the first builder wrote it, so kernels built here equal the recorded ones
    return {"cells": [{"cell_type": "markdown", "metadata": {},
                       "source": f"# rs-dry {script_name}\n\nRuns `dry/rs/{script_name}` unchanged "
                                 f"(sha256 {sha}). See `dry/rs/DESIGN.md`."},
                      {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": code}],
            "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                         "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


def slug(run_id):
    return "open3d-" + re.sub(r"[_.]", "-", run_id).lower()


def write_kernel(parent, owner, kernel_slug, script_name, text, sha, libs, attach, env=None, notes="record"):
    """One kernel folder: the notebook, kernel-metadata.json and launch.json (what was shipped, for the download
    check). attach: full kernel slugs whose output the session reads. Returns the folder."""
    k = Path(parent) / kernel_slug
    k.mkdir(parents=True, exist_ok=True)
    nb = notebook(script_name, text, sha, libs, env, notes)
    (k / f"{Path(script_name).stem}.ipynb").write_text(json.dumps(nb, indent=1), encoding="utf-8")
    (k / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{owner}/{kernel_slug}", "title": kernel_slug, "code_file": f"{Path(script_name).stem}.ipynb",
        "language": "python", "kernel_type": "notebook", "is_private": True, "enable_gpu": False,
        "enable_tpu": False, "enable_internet": True, "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [f"{owner}/{a}" for a in attach]}, indent=1), encoding="utf-8")
    (k / "launch.json").write_text(json.dumps({
        "kernel": f"{owner}/{kernel_slug}", "env": dict(env or {}),
        "sha256": {script_name: sha, **{n: h for n, _, h in libs}},
        "attached": [f"{owner}/{a}" for a in attach]}, indent=1), encoding="utf-8")
    return k


def find_sidecars(runner, root):
    """The files `runner` reads as "$bundle/<name>", each found in the repository at `root` by its name and the
    sha256 the runner pins for it (so a stale copy is never picked)."""
    text, _ = script_text(runner)
    pins = {n: h for h, n in PINNED.findall(text)}
    names = set(re.findall(r'"\$bundle/([\w.]+)"', text)) - {Path(runner).name}
    read = [n for n in pins if n in names]          # in pin order, which is the order the builders shipped them
    unpinned = sorted(names - set(pins))
    if unpinned:
        raise ValueError(f"{Path(runner).name} reads {unpinned} without pinning a sha256: pass them as sidecars")
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=root, capture_output=True,
                            text=True, check=True).stdout.splitlines()
    found = []
    for n in read:
        hits = {Path(root, p) for p in listed if Path(p).name == n and script_text(Path(root, p))[1] == pins[n]}
        if not hits:
            raise ValueError(f"no file named {n} with the sha256 {Path(runner).name} pins ({pins[n][:12]}...)")
        # equal bytes ship the same kernel; prefer the live file over copies kept in records
        found.append(min(hits, key=lambda p: ("record" in p.parts, len(p.parts), p)))
    return found


def flow_kernel(parent, runner, run_id, sidecars=(), attach=(S1_BUILD,), owner=OWNER):
    """The kernel for one flow run: `runner` with `sidecars` beside it, G1_RUN_ID=run_id. Refuses a sidecar the
    runner does not read, a sidecar whose bytes differ from the hash the runner pins (it would stop on Kaggle and
    use up the run id), and an existing folder (a run's kernel is never rewritten)."""
    runner = Path(runner)
    text, sha = script_text(runner)
    libs = [(Path(p).name, *script_text(p)) for p in sidecars]
    names = [n for n, _, _ in libs]
    unread = [n for n in names if f'"$bundle/{n}"' not in text]
    if unread:
        raise ValueError(f"{runner.name} does not read {unread} from its bundle")
    pinned = {n: h for h, n in PINNED.findall(text) if f'"$bundle/{n}"' in text}   # every pinned file it reads
    shipped = {n: h for n, _, h in libs}
    if pinned != shipped:
        raise ValueError(f"sidecars differ from the hashes {runner.name} pins: pinned {pinned}, local {shipped}")
    if (Path(parent) / slug(run_id)).exists():
        raise ValueError(f"kernel folder {slug(run_id)} exists: use a new run id")
    return write_kernel(parent, owner, slug(run_id), runner.name, text, sha, libs, list(attach),
                        {"G1_RUN_ID": run_id}, notes="notebook")


def cli_path(path, windows=os.name == "nt"):
    """The path as the Kaggle CLI sees it: through WSL on Windows (D:\\a\\b -> /mnt/d/a/b), unchanged elsewhere."""
    if not windows:
        return str(Path(path).resolve())
    p = Path(path).resolve()
    return f"/mnt/{p.drive[0].lower()}{p.as_posix()[2:]}"


def kaggle(*args, timeout=900, check=False):
    """Run the Kaggle CLI (in WSL on Windows, where it is ~/kgl/bin/kaggle; `kaggle` on PATH elsewhere) with the token
    passed through the environment; returns its stdout and stderr (check: a non-zero exit raises ValueError)."""
    env = dict(os.environ, KAGGLE_API_TOKEN=TOKEN.read_text(encoding="utf-8").strip(), WSLENV="KAGGLE_API_TOKEN")
    if os.name == "nt":
        cmd = ["wsl", "-e", "bash", "-lc", "~/kgl/bin/kaggle " + " ".join(map(shlex.quote, args))]
    else:
        cmd = ["kaggle", *args]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False,
                       encoding="utf-8", errors="replace")      # the CLI prints non-UTF-8 bytes (progress bars)
    out = (r.stdout + r.stderr).strip()
    if check and r.returncode:
        raise ValueError(f"kaggle {' '.join(args[:2])} exited {r.returncode}: {out}")
    return out


def push(kernel_dir):
    return kaggle("kernels", "push", "-p", cli_path(kernel_dir), check=True)


def status(kernel):
    """COMPLETE, ERROR, CANCEL..., RUNNING, QUEUED, or the CLI's message when it gives none."""
    out = kaggle("kernels", "status", kernel).splitlines()[-1:] or [""]
    m = re.search(r"KernelWorkerStatus\.(\w+)|status \"(\w+)\"", out[0])
    return (m[1] or m[2]).upper() if m else out[0]


def text(path):
    try:
        return Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def sha256sums(body):
    """{path: sha256} from sha256sum output, or None if any non-empty line is not one."""
    lines = [SUM_LINE.fullmatch(s.strip()) for s in body.splitlines() if s.strip()]
    return None if not all(lines) else {m[2].lstrip("*"): m[1] for m in lines}


def missing(d, run_id=None, script_sha=None):
    """What keeps a download from being complete and this run's: the notebook's exit code, the end marker when the
    exit code is 0 (a runner exits 0 only after writing it), every file the end marker binds with its sha256, the
    run id in record/run_id.txt, and the notebook's script hashes against launch.json's. Empty: complete."""
    d = Path(d)
    gaps = []
    script = text(d / "notebook" / "script.sha256")
    if script is None:
        gaps.append("notebook/script.sha256")
    elif script_sha is not None and sha256sums(script) != script_sha:
        gaps.append("notebook/script.sha256 (differs from launch.json)")
    code = text(d / "notebook" / "notebook_exit_code.txt")
    if code is None:
        return ["notebook/notebook_exit_code.txt"] + gaps
    seen = text(d / "record" / "run_id.txt")
    if run_id and seen is not None and seen.strip() != run_id:
        gaps.append(f"record/run_id.txt (names {seen.strip()!r}, not {run_id!r})")
    marker = text(d / "record" / "complete.txt")
    if marker is None:
        return (["record/complete.txt"] if code.strip() == "0" else []) + gaps
    bound = sha256sums("\n".join(marker.splitlines()[1:]))
    if bound is None:
        return ["record/complete.txt (malformed)"] + gaps
    for name, digest in bound.items():
        f = d / name
        if not f.is_file():
            gaps.append(name)
        elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            gaps.append(f"{name} (sha256 differs)")
    return gaps


def pull(kernel, dest, kernel_dir=None, tries=3):
    """Download a finished kernel's output into a fresh folder beside dest and move it to dest (with launch.json
    from its kernel folder) only when `missing` finds nothing; retries a failed or incomplete download. dest must be
    absent or empty. Returns what is still missing; the last attempt's folder is kept for inspection."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} is not empty: pull into a new folder")
    dest.parent.mkdir(parents=True, exist_ok=True)
    launch = json.loads((Path(kernel_dir) / "launch.json").read_text(encoding="utf-8")) if kernel_dir else {}
    run_id = launch.get("env", {}).get("G1_RUN_ID") or kernel.rsplit("/", 1)[-1].removeprefix("open3d-")
    gaps, stage = [], None
    for _ in range(tries):
        if stage:
            shutil.rmtree(stage)
        stage = Path(tempfile.mkdtemp(prefix=f".{dest.name}.", dir=dest.parent))
        try:
            kaggle("kernels", "output", kernel, "-p", cli_path(stage), "--page-size", "200", timeout=3600, check=True)
        except (ValueError, subprocess.TimeoutExpired) as e:
            gaps = [f"download failed: {e}"[:500]]
            continue
        gaps = missing(stage, run_id, launch.get("sha256"))
        if not gaps:
            if kernel_dir:
                (stage / "launch.json").write_bytes((Path(kernel_dir) / "launch.json").read_bytes())
            if dest.exists():
                dest.rmdir()
            stage.rename(dest)
            return []
    return gaps + [f"(last attempt kept in {stage})"]


def watch(kernel, every_s=300, max_h=12.0, log=print):
    """Poll until the kernel ends; returns its final status (or the last one seen after max_h)."""
    end, s = time.monotonic() + max_h * 3600, ""
    while time.monotonic() < end:
        s = status(kernel)
        log(f"{time.strftime('%H:%M')} {kernel} {s}")
        if s.startswith(DONE):
            return s
        time.sleep(every_s)
    return s
