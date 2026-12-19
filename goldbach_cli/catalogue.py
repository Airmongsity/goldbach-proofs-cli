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
    cli_command,
    command,
    current_branch,
    infer_problem_for_gap,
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


def task_detail(ident, hint):
    """Resolve an exact task ID once, including desks with ambiguous or multi-part slugs."""
    from types import SimpleNamespace
    from . import v3_control

    if not isinstance(ident, str) or not GAP_ID.fullmatch(ident):
        raise SystemExit(hint)
    client = v3_control.build_client(SimpleNamespace(url=SITE))
    try:
        result = client.request("GET", f"/api/v1/tasks/{ident}")
    except (v3_control.ApiError, OSError) as exc:
        raise SystemExit(f"{hint} ({exc})") from None
    slug = result.get("desk") if isinstance(result, dict) else None
    if (not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
            or result.get("id") != ident):
        raise SystemExit(hint)
    return result


def resolve_task_problem(ident, problem=None):
    """Use the requested desk or local catalogue first. Never guess a dynamic slug from a task prefix."""
    known = infer_problem_for_gap(ident, problem, fallback=None)
    if known is not None:
        return known
    hint = f"Could not determine the desk for {ident}. Pass --problem DESK from the task listing."
    return task_detail(ident, hint)["desk"]


def list_tasks(problem, limit, *, ready_only=False, include_challenges=False, full_statement=False, compact=False):
    from types import SimpleNamespace
    from . import v3_control

    if limit < 1:
        raise ValueError("Task limit must be positive")
    client = v3_control.build_client(SimpleNamespace(url=SITE))
    auth_hint = (
        f"Run {cli_command('auth', '--problem', problem, '--refresh')} for a contributor pass "
        "or configure a matching v3 bearer token (GB_TOKEN)."
    )
    if not client.token and not getattr(client, "contributor_pass", ""):
        raise ValueError(f"GET /api/v1/tasks requires authentication. {auth_hint}")

    # Server summaries lack challenge_only. To exclude research challenges we
    # must filter full pages, then project compact fields locally. No per-ID scan.
    compact = compact or (not full_statement and limit > v3_control.MAX_FULL_TASK_LIST_LIMIT)
    use_summary = compact and include_challenges
    page_cap = 200 if use_summary else v3_control.MAX_FULL_TASK_LIST_LIMIT
    rows = {}
    offset = 0
    total = None
    batch = []
    while len(rows) < limit:
        # When filters discard most records, asking for one missing row at a
        # time can otherwise turn a tiny shortlist into hundreds of requests.
        batch_limit = page_cap if offset > len(rows) else min(page_cap, limit - len(rows))
        params = {"desk": problem, "status": "open", "limit": batch_limit, "offset": offset}
        if ready_only:
            params["ready_only"] = "1"
        if use_summary:
            params["summary"] = "1"
        try:
            page = client.request("GET", "/api/v1/tasks", params=params)
        except v3_control.ApiError as error:
            hint = f" {auth_hint}" if error.status == 401 else ""
            raise ValueError(f"{error}{hint}") from error
        if not isinstance(page, dict) or not isinstance(page.get("tasks"), list):
            raise ValueError("Malformed task listing: expected an object containing a tasks array")
        batch = page["tasks"]
        count = page.get("total")
        total = count if type(count) is int and count >= 0 else None
        if not batch:
            break
        before = len(rows)
        for row in batch:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
                raise ValueError("Malformed task listing: each task needs an ID")
            ident = row["id"]
            if row.get("desk", problem) != problem:
                raise ValueError(f"Unexpected task desk for {ident}. Check the --problem filter and GOLDBACH_SITE.")
            if ((not include_challenges and row.get("challenge_only")) or row.get("claims_closed")
                    or row.get("status", "open") != "open"):
                rows.pop(ident, None)
                continue
            if compact:
                fields = ("id", "desk", "status", "statement_sha256", "updated_at",
                          "points", "readiness", "challenge_only", "hard_flag")
                row = {key: row[key] for key in fields if key in row}
            rows[ident] = row
        # The queue may move between pages. Preserve first-seen order and
        # newest values, counting server rows (including duplicates) for offset.
        offset += len(batch)
        if total is not None and offset >= total:
            break
        if total is None and (len(batch) < batch_limit or len(rows) <= before):
            break

    tasks = list(rows.values())[:limit]
    return {
        "problem": problem, "desk": problem,
        "available": len(tasks), "total": total if total is not None else offset,
        "has_more": len(rows) > limit or (bool(batch) and total is not None and offset < total),
        "tasks": tasks,
    }


def matching_task(gap, expected, kind, problem):
    if not isinstance(gap, dict):
        return False
    ident, statement, module = (gap.get(key) for key in ("id", "statement", "module"))
    imports = gap.get("imports", [])
    if (not isinstance(ident, str) or not GAP_ID.fullmatch(ident)
            or not isinstance(statement, str) or not statement.strip() or not isinstance(module, str)
            or not isinstance(imports, list) or not all(isinstance(name, str) for name in imports)):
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
    modules = gap.get("imports") or []
    imports = dict.fromkeys(modules if "without-mathlib" in (gap.get("proof_flags") or ()) else ["Mathlib", *modules])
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


def _catalogue_path(problem):
    return "research/gaps.json" if problem == "goldbach" else "research/problems.json"


def _has_catalogue(problem):
    """A standalone read can run outside Git. Git submissions still require a registry."""
    try:
        return bool(command("git", "ls-tree", "--full-tree", "HEAD", "--", _catalogue_path(problem)))
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def prepared_task(ident, kind, problem, base=None, cut_id=None):
    request = {"gap": ident, "kind": kind}
    if kind == "cut":
        request["cut_id"] = cut_id or secrets.token_hex(12)
    response = desk("prepare-task", request, problem=problem)
    gap = response.get("gap")
    if not isinstance(gap, dict) or gap.get("id") != ident or response.get("kind") != kind:
        raise SystemExit("Desk prepare-task returned the wrong task or kind. Check --problem and --kind.")
    if base is None and not _has_catalogue(problem):
        # There is no comparison to a local checkout here. Validate the target
        # shape using the dynamic-task rules before rendering a read-only stub.
        if not matching_task({**gap, "dynamic": True}, None, kind, problem):
            raise SystemExit("Desk prepare-task returned an invalid module, path, statement or imports.")
        return gap

    registry = json.loads(command("git", "show", f"{base or 'HEAD'}:{_catalogue_path(problem)}"))
    if problem != "goldbach":
        registry = registry.get(problem, {"gaps": []})
    expected = next((entry for entry in registry["gaps"] if entry["id"] == ident), None)
    if not matching_task(gap, expected, kind, problem):
        raise SystemExit("The published target differs from the local catalogue. Update the proof checkout and retry.")
    return gap


def direct_receipt(git_dir, args):
    head = command("git", "rev-parse", "HEAD")
    parts = [args.problem, args.gap, args.kind, head]

    def receipt_path(keys):
        key = hashlib.sha256("\n".join(keys).encode()).hexdigest()
        return git_dir / f"goldbach-direct-{key}.json"

    path = receipt_path([SITE, *parts])
    for candidate in (path, receipt_path(parts)):  # Existing receipts used an unscoped filename.
        if candidate.is_file():
            return candidate, None
    if args.action in ("status", "cancel"):
        raise SystemExit("No direct submission receipt for this task at the current commit. "
                         "Check --problem, --kind and HEAD. For a claim use status without --gap. "
                         "For an archive use submit PATH --gap ID --status.")
    try:
        base = command("git", "merge-base", "HEAD", "origin/main")
    except subprocess.CalledProcessError:
        raise SystemExit("Git could not find a common base with origin/main. Check the proof remote and "
                         "fetch its main branch and enough history, or use submit PATH --gap ID.") from None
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
        "site": SITE,
        "problem": args.problem,
        "kind": args.kind,
        "gap": gap,
        "base": base,
        "branch": current_branch(),
    }
    if args.dry_run:
        return path, state
    state.update(handle=authenticated_login(), token=secrets.token_urlsafe(32))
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
    return path, None
