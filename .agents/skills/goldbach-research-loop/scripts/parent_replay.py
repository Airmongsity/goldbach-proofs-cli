"""Rehearse a trusted local proof plan. No network, ledger transitions or scoring."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import time

from lean_elab import lean_path
from mols_release_gate import checked_file, digest, raw_hash, unique

RESULT = "GoldbachRouteReplayResult"
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
SHA = re.compile(r"[0-9a-f]{64}")


def ordered(plan):
    """Walk backward from the frozen goal, then compile each shared premise once."""
    nodes = plan["nodes"]
    if not isinstance(nodes, dict) or not nodes:
        raise ValueError("expected a nonempty node map")
    done, stack, order = set(), [], []

    def visit(name):
        if not isinstance(name, str) or not IDENT.fullmatch(name) or name not in nodes:
            raise ValueError(f"missing or invalid obligation: {name}")
        if name in stack:
            raise ValueError("circular route: " + " -> ".join(stack + [name]))
        if name in done:
            return
        node = nodes[name]
        if not isinstance(node, dict) or set(node) - {"goal", "needs", "proof", "task", "label"}:
            raise ValueError(f"invalid fields for {name}")
        if not isinstance(node.get("goal"), str) or not node["goal"].strip():
            raise ValueError(f"missing proposition for {name}")
        deps = node.get("needs", [])
        if (not isinstance(deps, list) or not all(isinstance(d, str) for d in deps)
                or len(set(deps)) != len(deps) or (deps and "task" in node)):
            raise ValueError(f"invalid prerequisites for {name}")
        if deps or "task" in node or "proof" in node or name == plan["root"]:
            if not isinstance(node.get("proof"), str) or not node["proof"].strip():
                raise ValueError(f"missing proof term for {name}")
        stack.append(name)
        for dep in deps:
            visit(dep)
        stack.pop()
        done.add(name)
        order.append(name)

    visit(plan["root"])
    if len(order) != len(nodes):
        raise ValueError("unreachable obligations: " + ", ".join(sorted(set(nodes) - done)))
    if "task" in nodes[plan["root"]]:
        raise ValueError("the parent cannot serve as its own input")
    return order


def local_source(root, spec):
    """Only pinned, reviewed files. Normalize Git's Windows checkouts to LF."""
    path = (root / spec["path"]).resolve()
    if not path.is_relative_to(root.resolve()) or path.suffix != ".lean":
        raise ValueError("expected a Lean source inside the local checkout")
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if not data or raw_hash(data) != spec["sha256"]:
        raise ValueError(f"local source hash mismatch: {spec['path']}")
    # These short self-contained sources share the imports of the enclosing plan.
    # Keep other commands intact. Complex multi-module projects should use imports.
    return re.sub(r"(?m)^[ \t]*import[ \t]+[^\n]*$", "", data.decode("utf-8-sig"))


def candidate(task, state, root, records):
    """Return the reviewed source or a reason to leave the parameter explicit."""
    required = {"id", "statement_sha256", "path", "declaration"}
    if not isinstance(task, dict) or set(task) not in (required, required | {"sha256"}):
        raise ValueError("a task needs its id, statement_sha256, path and Lean declaration")
    if (not all(isinstance(v, str) and v for v in task.values())
            or not SHA.fullmatch(task["statement_sha256"])
            or not all(IDENT.fullmatch(n) for n in task["declaration"].split("."))
            or ("sha256" in task and not SHA.fullmatch(task["sha256"]))):
        raise ValueError("invalid task binding")
    row = state.get("tasks", {}).get(task["id"])
    if not row:
        return None, "task_missing"
    if row.get("statement_sha256") != task["statement_sha256"]:
        return None, "statement_changed"
    if row.get("status") != "proved":
        return None, "refuted" if row.get("status") == "refuted" else "not_proved"
    resolved = row.get("resolved_sha256")
    if not isinstance(resolved, str) or not SHA.fullmatch(resolved) or task.get("sha256", resolved) != resolved:
        return None, "proof_missing_or_changed"
    # A future proof can be unknown when the plan is frozen. In that case
    # require its existing local independent review, including the record file.
    trusted = "sha256" in task
    for entry in state.get("reintegrations", {}).values():
        if not (entry.get("task_id") == task["id"] and entry.get("kind") == "proof"
                and entry.get("statement_sha256") == task["statement_sha256"]
                and entry.get("evidence_sha256") == resolved):
            continue
        if entry.get("status") == "not_applicable":
            return None, "not_applicable"
        if not trusted and entry.get("status") in ("verified", "reintegrated"):
            author = (entry.get("contributor") or "").strip().casefold().lstrip("@")
            reviewer = (entry.get("reviewer") or "").strip().casefold().lstrip("@")
            if not author or not reviewer or author == reviewer:
                continue
            try:
                checked_file({"path": entry.get("record"), "sha256": entry.get("record_sha256")}, records)
                trusted = True
            except (ValueError, OSError):
                continue
    if not trusted:
        return None, "awaiting_local_review"
    try:
        return local_source(root, dict(task, sha256=resolved)), None
    except (OSError, ValueError) as exc:
        return None, f"local_source_unavailable: {exc}"


def inspect_step(step, deps, task):
    """Check references in the elaborated term, without claiming logical necessity."""
    if not deps and not task:
        return ""
    check = f'''run_cmd do
  let .thmInfo info ← Lean.getConstInfo "{step}".toName | throwError "expected theorem"
'''
    if task:
        name = task["declaration"]
        return check + f'''  unless (info.value.find? (·.isConstOf "{name}".toName)).isSome do
    throwError "adapter did not reference {name}"'''
    return check + f'''  let mut body := info.value
  for dep in {json.dumps(deps)} do
    let .lam _ _ b _ := body | throwError "missing binder for {{dep}}"
    unless b.hasLooseBVar 0 do
      throwError "unused input {{dep}}"
    body := b'''


def render(plan, order, sources, remaining):
    nodes = plan["nodes"]
    header = [f"import {module}" for module in dict.fromkeys(["Lean", *plan.get("imports", [])])]
    chunks = header
    for path, content in sources.items():
        # A name already in the import environment or supplied by another
        # file cannot be attributed to this task, even if the adapter uses it.
        tasks = {name: node["task"]["declaration"] for name, node in nodes.items()
                 if name not in remaining and node.get("task", {}).get("path") == path}
        for name, decl in tasks.items():
            chunks.append(f'''-- obligation {name}
run_cmd do
  if (← Lean.getEnv).contains "{decl}".toName then
    throwError "declaration already present before task source: {decl}"''')
        chunks.append(content)
        for name, decl in tasks.items():
            chunks.append(f'''-- obligation {name}
run_cmd do
  let .thmInfo _ ← Lean.getConstInfo "{decl}".toName | throwError "expected theorem {decl}"''')
    chunks += [plan.get("setup", ""), "set_option autoImplicit false"]

    def bind(names):
        return " ".join(f"({n} : ({nodes[n]['goal']}))" for n in names)

    # Check each reduction in isolation: a sibling cannot supply a local hypothesis.
    body = []
    for name in order:
        if name in remaining:
            continue
        node = nodes[name]
        deps = node.get("needs", [])
        step = f"gbReplayStep_{name}"
        chunks.append(f"-- obligation {name}\ntheorem {step} {bind(deps)} : ({node['goal']}) := {node['proof']}")
        chunks.append(inspect_step(step, deps, node.get("task")))
        args = " ".join(deps)
        body.append(f"  have {name} : ({node['goal']}) := {step} {args}".rstrip())
    target = nodes[plan["root"]]["goal"]
    chunks.append(f"-- obligation {plan['root']}\ntheorem {RESULT} {bind(remaining)} : ({target}) := by")
    chunks += body + [f"  exact {plan['root']}", f"#print axioms {RESULT}"]
    return "\n".join(chunks) + "\n"


def audit_output(source, proc):
    """Demand a real audit for the assembled declaration, not just exit code 0."""
    audit = []
    lines = source.splitlines()
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        msg = json.loads(line)
        data = msg.get("data", "")
        n = msg.get("pos", {}).get("line", 0)
        if msg.get("severity") == "error" or msg.get("kind") == "hasSorry":
            owner = next((s[14:] for s in reversed(lines[:n]) if s.startswith("-- obligation ")), "source")
            raise ValueError(f"{owner} (line {n}): {data[:1200]}")
        if n != len(lines) or msg.get("severity") != "information":
            continue
        if data == f"'{RESULT}' does not depend on any axioms":
            audit.append([])
        match = re.fullmatch(rf"'{RESULT}' depends on axioms: \[([^\]]*)\]", data)
        if match:
            audit.append([a.strip() for a in match[1].split(",") if a.strip()])
    if proc.returncode or len(audit) != 1:
        raise ValueError(f"Lean exit {proc.returncode}, missing or ambiguous target audit: {proc.stderr[:500]}")
    if set(audit[0]) - ALLOWED:
        raise ValueError("unexpected axioms: " + ", ".join(audit[0]))
    return audit[0]


def check_lean(source):
    project = os.environ.get("GOLDBACH_LEAN_REPO", "")
    if not project or not Path(project).is_dir():
        raise ValueError("set GOLDBACH_LEAN_REPO to a trusted local Lean project")
    lean = os.environ.get("GOLDBACH_LEAN", "lean")
    if os.path.dirname(lean):
        lean = os.path.abspath(lean)
    # Do not forward polling credentials to the compiler. Local Lean code and
    # dependencies still need to be trusted, this is not process isolation.
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "USERPROFILE", "HOME",
               "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL",
               "ELAN_HOME", "ELAN_TOOLCHAIN", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env["LEAN_PATH"] = lean_path()
    proc = subprocess.run([lean, "--json", "--stdin"], cwd=project, env=env, input=source,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    return audit_output(source, proc)


def replay(plan, state, root, *, run=None, records=Path("."), poll_baseline=None):
    start = time.monotonic()
    if set(plan) - {"desk", "route", "root", "nodes", "imports", "sources", "setup"}:
        raise ValueError("unknown plan fields")
    order = ordered(plan)
    nodes = plan["nodes"]
    target = nodes[plan["root"]]["goal"]
    parent = state.get("parent_target")
    if parent and parent.get("statement_sha256") != raw_hash(target.encode()):
        raise ValueError("replay goal differs from the watched parent statement")
    sources, blocked, used, bindings = {}, {}, [], {}
    for spec in plan.get("sources", []):
        sources[spec["path"]] = local_source(root, spec)
    for name in order:
        node = nodes[name]
        if "task" in node:
            task = node["task"]
            if parent and task.get("id") == parent["id"]:
                raise ValueError("parent task cannot discharge its own premise")
            content, reason = candidate(task, state, root, records)
            row = state.get("tasks", {}).get(task["id"], {})
            bindings[name] = dict(task_id=task["id"], declaration=task["declaration"],
                                  statement_sha256=task["statement_sha256"],
                                  observed_sha256=row.get("resolved_sha256"),
                                  observed_status=row.get("status"))
            if reason:
                blocked[name] = reason
            else:
                sources[task["path"]] = content
                used.append(name)
        elif "proof" not in node:
            blocked[name] = "open"
    remaining = list(blocked)
    text = render(plan, order, sources, remaining)
    result = dict(route=plan["route"], root=plan["root"], target=target,
                  plan_hash=digest(plan), source_sha256=raw_hash(text.encode()),
                  order=order, remaining=remaining, blocked=blocked, bindings=bindings,
                  obligations={n: dict(goal=nodes[n]["goal"], label=nodes[n].get("label", n),
                                       needs=nodes[n].get("needs", []),
                                       task_id=nodes[n].get("task", {}).get("id")) for n in order})
    # Polls are event-driven. Skipping an unchanged input produces no verdict
    # or axiom receipt. Explicit offline replay always invokes Lean.
    if bindings:
        result["input_hash"] = digest([result["plan_hash"], result["source_sha256"], bindings, blocked])
        if poll_baseline and poll_baseline.get("input_hash") == result["input_hash"]:
            return dict(result, status="unchanged", used=[], last_checked_utc=poll_baseline["checked_utc"],
                        elapsed_s=round(time.monotonic() - start, 3))

    def timing():
        return dict(elapsed_s=round(time.monotonic() - start, 3),
                    checked_utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"))

    try:
        axioms = (run or check_lean)(text)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        # A bad adapter must not turn a scheduled proof into a discharged premise.
        return dict(result, status="failed", used=[], attempted=used, **timing(),
                    remaining=[n for n in order if n in blocked or n in used],
                    diagnostic=str(exc)[:1400])
    return dict(result, status="conditional" if remaining else "closed_local", used=used, axioms=axioms,
                **timing())


def load_plans(cfg, directory):
    """Read each pinned graph once for both discovery and replay."""
    plans = []
    for spec in cfg.get("parent_replays", []):
        raw = checked_file(spec, directory)
        plan = json.loads(raw, object_pairs_hook=unique)
        if plan["desk"] != cfg["slug"] or not isinstance(plan["route"], str) or not plan["route"]:
            raise ValueError("invalid replay route or desk binding")
        if any(plan["route"] == p["route"] for p in plans):
            raise ValueError("duplicate replay route")
        ordered(plan)
        plans.append(plan)
    return plans


def desk_replays(plans, state, directory, *, polling=False):
    """One plan per alternative route. Never combine premises across routes."""
    reports = []
    project = os.environ.get("GOLDBACH_LEAN_REPO", "")
    if not project:
        raise ValueError("set GOLDBACH_LEAN_REPO before replay")
    for plan in plans:
        previous = state.get("parent_replays", {}).get(plan["route"], {})
        report = replay(plan, state, Path(project).resolve().parent, records=directory,
                        poll_baseline=previous if polling else None)
        if previous.get("plan_hash") == report["plan_hash"] and report["status"] in ("closed_local", "conditional"):
            report["discharged"] = [n for n in previous["remaining"] if n not in report["remaining"]]
            report["reopened"] = [n for n in report["remaining"] if n not in previous["remaining"]]
        reports.append(report)
    return reports


def remember_replays(state, reports):
    """Only a comparison baseline. Never reuse it as a proof or a verdict."""
    prior = state.get("parent_replays", {})
    saved = {}
    for r in reports:
        route = r["route"]
        if r["status"] == "unchanged":
            saved[route] = prior[route]
        elif r["status"] != "failed":
            saved[route] = {k: r[k] for k in ("plan_hash", "remaining", "checked_utc", "input_hash") if k in r}
        elif prior.get(route, {}).get("plan_hash") == r["plan_hash"]:
            # Retain a comparison point but always retry after a failure.
            saved[route] = {k: prior[route][k] for k in ("plan_hash", "remaining")}
    state["parent_replays"] = saved
