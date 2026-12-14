"""目录增量同步、可领任务列表查询与 Lean 证明模板生成。

【设计意图】
把「看题、选题、生成/清理本地证明骨架文件」等只读与脚手架操作从提交主流程中分离，保持 `submissions.py` 专注于认领与提交流程。

【核心实现】
- `catalogue_status()` 与 `list_tasks()`：拉取增量清单（配合 `manifest_digest` 节省流量）并格式化输出可领任务。
- `matching_task()`、`template_text()`、`write_template()`、`remove_released_stub()`：按领取回执自动生成标准 Lean 命题模板，归还任务时安全清理未修改的骨架文件。
"""

import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from .config import (
    GAP_ID,
    SITE,
    authenticated_login,
    command,
    current_branch,
    save,
)
from .http_auth import NoRedirect, desk, load_public_json, manifest_digest
from .lean_guard import space_modulo


def catalogue_status(problem, cache_dir):
    prefix = "" if problem == "goldbach" else "/problems/" + problem
    url = f"{SITE}{prefix}/api/catalogue-status?view=compact"
    cache = cache_dir / (problem + ".json")
    try:
        manifest = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    if isinstance(manifest, list):
        url += "&known_manifest=" + manifest_digest(manifest)
    data = load_public_json(urllib.request.build_opener(NoRedirect()), url)
    if "manifest" in data:
        manifest = data["manifest"]
    if not isinstance(manifest, list) or manifest_digest(manifest) != data["manifest_sha256"]:
        raise ValueError("Catalogue manifest does not match the returned status")
    if "manifest" in data:
        try:
            cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            save(cache, manifest)
        except OSError:
            pass  # A read-only cache still permits a complete response.
    proved = set(data["proved"])
    return {"catalogue_revision": data["catalogue_revision"], "desk": data["desk"],
            "gaps": [{"id": ident, "generated": generated, "statement_sha256": digest, "proved": i in proved}
                     for i, (ident, generated, digest) in enumerate(manifest)]}


def list_tasks(problem, limit, *, ready_only=False, include_challenges=False, full_statement=False, compact=False):
    from types import SimpleNamespace
    from . import v3_control

    target_url = os.environ.get("GOLDBACH_SITE", "").strip().rstrip("/") or None
    client = v3_control.build_client(SimpleNamespace(url=target_url))
    if not client.token and not getattr(client, "contributor_pass", ""):
        raise ValueError(
            "Task listing migrated to authenticated GET /api/v1/tasks. "
            "Run `python goldbach_cli.py auth` (GitHub contributor pass), "
            "`gb login --token <token>`, or set GB_TOKEN / GOLDBACH_AUTH_PASS."
        )

    use_summary = bool(compact or (not full_statement and limit > v3_control.MAX_FULL_TASK_LIST_LIMIT))
    page_cap = 200 if use_summary else v3_control.MAX_FULL_TASK_LIST_LIMIT
    tasks = []
    payload = None
    offset = 0
    while len(tasks) < limit:
        batch_limit = min(page_cap, limit - len(tasks))
        params = {
            "desk": problem,
            "status": "open",
            "limit": batch_limit,
            "offset": offset,
        }
        if ready_only:
            params["ready_only"] = "1"
        if use_summary:
            params["summary"] = "1"
        try:
            payload = client.request("GET", "/api/v1/tasks", params=params)
        except v3_control.ApiError as error:
            raise ValueError(str(error)) from error
        if not isinstance(payload, dict) or not isinstance(payload.get("tasks"), list):
            raise ValueError("Task desk returned malformed JSON payload")
        batch = payload["tasks"]
        if not include_challenges and not use_summary:
            filtered = [t for t in batch if not t.get("challenge_only")]
        else:
            filtered = batch
        tasks.extend(filtered)
        offset += len(batch)
        total = payload.get("total")
        if not batch or (isinstance(total, int) and offset >= total):
            break
    total_val = payload.get("total", len(tasks)) if isinstance(payload, dict) else len(tasks)
    return {
        "problem": problem,
        "desk": problem,
        "available": total_val,
        "total": total_val,
        "tasks": tasks[:limit],
    }


def matching_task(gap, expected, kind, problem):
    ident, statement, module = (gap.get(key, "") for key in ("id", "statement", "module"))
    if not GAP_ID.fullmatch(ident) or not statement or not isinstance(module, str):
        return False
    if expected:
        if any(gap.get(key) != expected.get(key) for key in ("statement", "imports")):
            return False
        ordinary_module = expected["module"]
    elif gap.get("dynamic") is True:
        if not all(re.fullmatch(
                r"(?:ResearchSupport|Conjectures)(?:\.[A-Za-z][A-Za-z0-9_]*)+", name)
                for name in gap.get("imports", [])):
            return False
        if kind == "prove":
            if not re.fullmatch(r"Conjectures\.[A-Z][A-Za-z0-9]*(?:\.[A-Za-z0-9_]+)+", module):
                return False
            ordinary_module = module
        else:
            ordinary_module = ""
    else:
        key = hashlib.sha256((problem + "\n" + statement).encode()).hexdigest()[:24]
        if ident != f"L-{problem}-cut-{key}" or not all(re.fullmatch(
                r"(?:ResearchSupport|Conjectures)(?:\.[A-Za-z][A-Za-z0-9_]*)+", name)
                for name in gap.get("imports", [])):
            return False
        ordinary_module = "Conjectures.Cuts.Task" + key
    if kind == "prove":
        if module != ordinary_module or (expected and gap.get("file") != expected.get("file")):
            return False
    elif not re.fullmatch(r"Conjectures\.Cuts\." + kind.title() + r"[0-9a-f]{24}", module):
        return False
    return gap.get("file") == "lean/" + module.replace(".", "/") + ".lean"


def template_text(gap, kind):
    """The stub `claim` writes for kinds that need a hand-written file."""
    imports = ["Mathlib", *gap.get("imports", [])]
    header = "".join(f"import {name}\n" for name in imports)
    statement = "(" + space_modulo(gap["statement"]) + ")"
    binders = ""
    if kind == "cut":
        header += "\n-- Replace both sample premises with independent closed propositions.\n"
        header += "-- Optional bilingual descriptions, one pair per premise:\n"
        header += "-- For example, use child 1 zh: and child 1 en: in separate line comments.\n"
        binders = " (h₁ : True) (h₂ : True)"
    elif kind == "refute":
        statement = "¬ " + statement
    return f"{header}\ntheorem {gap['module']}{binders} : {statement} := by\n  sorry\n"


def write_template(gap, kind):
    file = Path(gap["file"])
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(template_text(gap, kind))


def remove_released_stub(gap, kind):
    """Drop the pristine stub `claim` generated when its lease is released.

    A released claim leaves `lean/.../Task<hex>.lean` untracked, and the next
    `claim` then refuses to run on a dirty worktree with no clue why. Only the
    untouched stub is removed: a tracked file, or any local edit, stays.
    """
    file = Path(gap["file"])
    try:
        if not file.is_file():
            return False
        status = command("git", "status", "--porcelain", "--untracked-files=all", "--", str(file))
        if not status.startswith("??"):
            return False
        if file.read_text(encoding="utf-8") != template_text(gap, kind):
            return False
        file.unlink()
    except (OSError, subprocess.SubprocessError):
        return False
    try:
        file.parent.rmdir()  # only succeeds when the claim created the directory
    except OSError:
        pass
    return True


def prepared_task(ident, kind, problem, base, cut_id=None):
    request = {"gap": ident, "kind": kind}
    if kind == "cut":
        request["cut_id"] = cut_id or secrets.token_hex(12)
    response = desk("prepare-task", request, problem=problem)
    gap = response["gap"]
    registry = (
        json.loads(command("git", "show", f"{base}:research/gaps.json"))
        if problem == "goldbach"
        else json.loads(command("git", "show", f"{base}:research/problems.json")).get(problem, {"gaps": []})
    )
    expected = next((entry for entry in registry["gaps"] if entry["id"] == ident), None)
    if gap.get("id") != ident or response.get("kind") != kind or not matching_task(gap, expected, kind, problem):
        raise SystemExit("The published target differs from the local catalogue. Update the checkout and retry.")
    return gap


def direct_receipt_path(git_dir, args):
    head = command("git", "rev-parse", "HEAD")
    key = hashlib.sha256("\n".join([args.problem, args.gap, args.kind, head]).encode()).hexdigest()
    path = git_dir / f"goldbach-direct-{key}.json"
    if path.is_file():
        return path
    if args.action in ("status", "cancel"):
        raise SystemExit("No direct submission receipt for this task at the current commit.")
    base = command("git", "merge-base", "HEAD", "origin/main")
    cut_id = None
    if args.kind == "cut":
        added = command("git", "diff", "--diff-filter=A", "--name-only", base, head)
        match = re.fullmatch(r"lean/Conjectures/Cuts/Cut([0-9a-f]{24})\.lean", added)
        if not match:
            raise SystemExit("Commit the single Cut file returned by prepare.")
        cut_id = match[1]
    gap = prepared_task(args.gap, args.kind, args.problem, base, cut_id)
    state = {
        "direct": True,
        "problem": args.problem,
        "kind": args.kind,
        "gap": gap,
        "base": base,
        "branch": current_branch(),
        "handle": authenticated_login(),
        "token": secrets.token_urlsafe(32),
    }
    # Publish a complete receipt once, even when two processes submit this checkout concurrently.
    fd, tmp = tempfile.mkstemp(dir=git_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(state, out)
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
    finally:
        os.unlink(tmp)
    return path
