"""Offline workflow checks plus opt-in end-to-end tests against real Lean."""
from copy import deepcopy
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from parent_replay import RESULT, audit_output, check_lean, ordered, remember_replays, replay
import watch_desks


class ParentReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "lean" / "Test.lean"
        self.source.parent.mkdir()
        raw = b"theorem fromDesk : True := True.intro\n"
        self.source.write_bytes(raw.replace(b"\n", b"\r\n"))
        version = sha256(b"True").hexdigest()
        digest = sha256(raw).hexdigest()
        task = dict(id="L-test", statement_sha256=version, path="lean/Test.lean", sha256=digest,
                    declaration="fromDesk")
        self.plan = dict(desk="goldbach", route="test", root="main", nodes={
            "main": dict(goal="True", needs=["h"], proof="h"),
            "h": dict(goal="True", proof="fromDesk", task=task),
        })
        solved = dict(status="proved", statement_sha256=version, resolved_sha256=digest)
        self.state = dict(tasks={"L-test": solved}, reintegrations={})

    def check_replay(self, remaining, used):
        sources = []

        def run(source):
            sources.append(source)
            return []

        before = deepcopy(self.state)
        result = replay(self.plan, self.state, self.root, run=run)
        self.assertEqual(self.state, before)
        self.assertEqual(result["remaining"], remaining)
        self.assertEqual(result["used"], used)
        self.assertEqual(result["status"], "conditional" if remaining else "closed_local")
        self.assertTrue(sources)
        self.assertEqual("fromDesk" in "\n".join(sources), "h" in used)

    def test_single_return_changes_only_the_matching_obligation(self):
        nodes = self.plan["nodes"]
        nodes["main"] = dict(goal="True ∧ True", needs=["h", "k"], proof="And.intro h k")
        nodes["k"] = dict(goal="True")
        self.check_replay(["k"], ["h"])
        nodes["main"] = dict(goal="True", needs=["h"], proof="h")
        del nodes["k"]
        self.check_replay([], ["h"])  # Archived LF hash matches the CRLF checkout.

    def test_shared_input_is_counted_once_across_both_branches(self):
        self.plan["nodes"].update({
            "left": dict(goal="True", needs=["h"], proof="h"),
            "right": dict(goal="True", needs=["h"], proof="h"),
            "main": dict(goal="True ∧ True", needs=["left", "right"],
                         proof="And.intro left right"),
        })
        self.check_replay([], ["h"])
        self.state["tasks"]["L-test"]["status"] = "open"
        self.check_replay(["h"], [])

    def test_stale_or_unavailable_proofs_stay_out_of_lean(self):
        solved = self.state["tasks"]["L-test"]
        for change in (dict(status="open"), dict(status="refuted"),
                       dict(statement_sha256="a" * 64), dict(resolved_sha256="b" * 64)):
            with self.subTest(change=change):
                self.state["tasks"]["L-test"] = dict(solved, **change)
                self.check_replay(["h"], [])
        self.state["tasks"].clear()
        self.check_replay(["h"], [])
        self.state["tasks"]["L-test"] = solved
        self.source.write_bytes(b"theorem fromDesk : True := by trivial\n")
        self.check_replay(["h"], [])
        self.source.unlink()
        self.check_replay(["h"], [])

    def test_invalid_graph_fails_before_lean(self):
        for bad in ({"main": dict(goal="True", needs=["h"])},
                    {"h": dict(goal="True", needs=["main"], proof="main")},
                    {"main": dict(goal="True", needs=["missing"], proof="missing")},
                    {"orphan": dict(goal="True")},
                    {"main": dict(goal="True", needs=["h", "h"], proof="h")}):
            with self.subTest(nodes=bad), self.assertRaises(ValueError):
                plan = deepcopy(self.plan)
                plan["nodes"].update(bad)
                replay(plan, self.state, self.root, run=lambda _: self.fail("invalid plan reached Lean"))

    def test_parent_identity_and_version(self):
        for parent in [dict(id="L-test", statement_sha256=sha256(b"True").hexdigest()),
                       dict(id="L-parent", statement_sha256="b" * 64)]:
            with self.subTest(parent=parent), self.assertRaises(ValueError):
                replay(self.plan, dict(self.state, parent_target=parent), self.root,
                       run=lambda _: self.fail("wrong parent reached Lean"))

    def test_audit_requires_one_real_receipt_for_the_last_line(self):
        data = f"'{RESULT}' depends on axioms: [propext, Classical.choice, Quot.sound]"

        def audit(*messages, line=2):
            stdout = "\n".join(json.dumps(dict(data=m, severity="information", pos={"line": line}))
                               for m in messages)
            return audit_output("proof\n#print axioms " + RESULT + "\n",
                                subprocess.CompletedProcess([], 0, stdout, ""))

        self.assertEqual(len(audit(data)), 3)
        for bad in [(), (data, data), (data.replace("propext", "sorryAx"),),
                    (data.replace("propext", "newAxiom"),)]:
            with self.subTest(messages=bad), self.assertRaises(ValueError):
                audit(*bad)
        with self.assertRaises(ValueError):
            audit(data, line=1)

    def test_failed_adapter_preserves_comparison_and_does_not_get_credit(self):
        def error(_):
            raise ValueError("wrong endpoint")

        prior = replay(self.plan, dict(tasks={}), self.root, run=lambda _: [])
        remember_replays(self.state, [prior])
        bad = replay(self.plan, self.state, self.root, run=error)
        self.assertEqual(bad["status"], "failed")
        self.assertEqual(bad["used"], [])
        self.assertEqual(bad["remaining"], ["h"])
        remember_replays(self.state, [bad])
        self.assertEqual(self.state["parent_replays"]["test"]["remaining"], ["h"])

    def test_lean_process_does_not_inherit_watcher_secrets(self):
        with patch.dict(os.environ, GOLDBACH_TOKEN="fake", GOLDBACH_AUTH_PASS="fake",
                        GOLDBACH_LEAN_REPO=str(self.root / "lean")), \
                patch("parent_replay.subprocess.run") as run, patch("parent_replay.audit_output"):
            check_lean("source")
        for key in ("GOLDBACH_TOKEN", "GOLDBACH_AUTH_PASS"):
            self.assertNotIn(key, run.call_args.kwargs["env"])

    def watch(self, *args):
        out = StringIO()
        argv = ["watch_desks.py", "--config", str(self.root / "watch-config.json"), *args]
        with patch.object(sys, "argv", argv), redirect_stdout(out):
            code = watch_desks.main()
        self.assertEqual(code, 0, out.getvalue())
        return out.getvalue()

    def write_config(self):
        plan = json.dumps(self.plan).encode()
        (self.root / "route.json").write_bytes(plan)
        spec = dict(path="route.json", sha256=sha256(plan).hexdigest())
        desk = dict(slug="goldbach", parent_replays=[spec])
        (self.root / "watch-config.json").write_text(json.dumps(dict(desks=[desk])), encoding="utf-8")

    def test_first_poll_then_local_review_then_withdrawal(self):
        task = self.plan["nodes"]["h"]["task"]
        del task["sha256"]  # A proof that did not exist when the plan was written.
        self.write_config()
        row = dict(self.state["tasks"]["L-test"], id="L-test", desk="goldbach", role="lemma")
        state_path = self.root / "watch-state.json"
        review = self.root / "review.md"
        review.write_bytes(b"test verification")
        with patch.dict(os.environ, GOLDBACH_LEAN_REPO=str(self.root / "lean")), \
                patch("watch_desks.http_get_json", return_value=(200, {})) as http, \
                patch("watch_desks.fetch_all_desk_tasks", return_value=(200, [row])) as fetch, \
                patch("watch_desks.time.sleep"), patch("parent_replay.check_lean", return_value=[]):
            self.watch("--with-replay")
            state = json.loads(state_path.read_bytes())["desks"]["goldbach"]
            key, = state["reintegrations"]
            self.assertIn("awaiting_local_review", (self.root / "LATEST-WATCH-REPORT.md").read_text("utf-8"))
            update = dict(status="verified", reviewer="other", contributor="author",
                          record=review.name, record_sha256=sha256(review.read_bytes()).hexdigest(),
                          evidence_sha256=row["resolved_sha256"], verification_stage="lean",
                          scope=dict(object="test", version="v1", mapping="direct",
                                     evidence_scope="fixed_sample", claim_scope="fixed_sample"),
                          checked_at="2020-01-01T00:00:00Z")
            request = dict(action="transition", key=key, desk="goldbach", update=update)
            path = self.root / "transition.json"
            path.write_bytes(json.dumps(request).encode())
            result = json.loads(self.watch("--reintegrate", str(path), "--with-replay"))
            self.assertEqual(result["parent_replays"][0]["discharged"], ["h"])
            self.assertEqual(result["net_new"], 0)
            before = state_path.read_bytes()
            self.assertEqual(json.loads(before)["desks"]["goldbach"]["reintegrations"][key]["status"], "verified")
            review.write_bytes(b"changed review")
            report = json.loads(self.watch("--replay"))["goldbach"][0]
            self.assertEqual(report["reopened"], ["h"])
            self.assertEqual(state_path.read_bytes(), before)
            http.assert_called_once()
            fetch.assert_called_once()
            review.write_bytes(b"test verification")
            row["status"] = "open"
            self.watch("--with-replay")
            self.assertIn("reopened: h", (self.root / "LATEST-WATCH-REPORT.md").read_text("utf-8"))

    def test_negative_review_excludes_even_a_pinned_source(self):
        task = self.plan["nodes"]["h"]["task"]
        self.state["reintegrations"]["review"] = dict(
            task_id=task["id"], kind="proof", statement_sha256=task["statement_sha256"],
            evidence_sha256=task["sha256"], status="not_applicable")
        self.check_replay(["h"], [])

    def test_enable_on_existing_desk_and_skip_unchanged_polls(self):
        del self.plan["nodes"]["h"]["task"]["sha256"]
        self.write_config()
        row = dict(self.state["tasks"]["L-test"], id="L-test", desk="goldbach", role="lemma")
        live = self.root / "watch-state.json"
        live.write_bytes(json.dumps(dict(schema_version=1, desks={"goldbach": self.state})).encode())
        with patch.dict(os.environ, GOLDBACH_LEAN_REPO=str(self.root / "lean")), \
                patch("watch_desks.http_get_json", return_value=(200, {})), \
                patch("watch_desks.fetch_all_desk_tasks", return_value=(200, [row])), \
                patch("watch_desks.time.sleep"), patch("parent_replay.check_lean", return_value=[]) as check:
            self.watch("--with-replay")
            self.watch("--with-replay")
            self.assertEqual(check.call_count, 1)
            report = json.loads((self.root / "latest-watch-result.json").read_bytes())["desks"][0]
            self.assertEqual(len(report["pending_reintegration"]), 1)
            self.assertEqual(report["newly_proved"], [])
            trial, = report["parent_replays"]
            self.assertEqual(trial["status"], "unchanged")
            self.assertNotIn("axioms", trial)
            self.assertNotIn("checked_utc", trial)
            self.assertEqual(trial["blocked"], {"h": "awaiting_local_review"})
            self.watch("--replay")
            self.assertEqual(check.call_count, 2)
            row["status"] = "open"
            self.watch("--with-replay")
            self.assertEqual(check.call_count, 3)

    def test_replay_failure_forces_retry_even_after_restoration(self):
        good = replay(self.plan, self.state, self.root, run=lambda _: [])
        remember_replays(self.state, [good])
        self.source.write_bytes(b"changed")
        prior = self.state["parent_replays"]["test"]
        broken = replay(self.plan, self.state, self.root, run=lambda _: [], poll_baseline=prior)
        self.assertEqual(broken["status"], "conditional")
        self.source.write_bytes(b"theorem fromDesk : True := True.intro\n")
        remember_replays(self.state, [dict(good, status="failed")])
        retry = replay(self.plan, self.state, self.root, run=lambda _: [],
                       poll_baseline=self.state["parent_replays"]["test"])
        self.assertEqual(retry["status"], "closed_local")

    def test_bundled_plans_and_hashes(self):
        directory = Path(__file__).resolve().parent.parent / "examples"
        for name, order in (("finite", ["hCover", "bounded"]), ("arc", ["hf", "ha", "hi", "strong"])):
            cfg = json.loads((directory / (name + "-watch.json")).read_bytes())["desks"][0]
            plan, = watch_desks.load_plans(cfg, directory)
            state = watch_desks.load_initial_desk_state(cfg, directory)
            task = plan["nodes"][order[0]]["task"]
            self.assertEqual(state["tasks"][task["id"]]["resolved_sha256"], task["sha256"])
            self.assertEqual(ordered(plan), order)

    @unittest.skipUnless(os.environ.get("GOLDBACH_TEST_REPLAY") == "1", "opt-in real Lean / Mathlib")
    def test_real_unused_inputs_and_untrusted_axioms(self):
        for name, replacement, diagnostic in [
            ("main", "True.intro", "unused input h"),
            ("h", "True.intro", "adapter did not reference fromDesk"),
            ("h", "by sorry", "sorry"),
            ("main", "by exact And.right (And.intro h localFake)", "unexpected axioms"),
        ]:
            with self.subTest(proof=replacement):
                plan = deepcopy(self.plan)
                plan["nodes"][name]["proof"] = replacement
                if "localFake" in replacement:
                    plan["setup"] = "axiom localFake : True"
                trial = replay(plan, self.state, self.root)
                self.assertEqual(trial["status"], "failed")
                self.assertIn(diagnostic, trial["diagnostic"])
        self.plan["nodes"]["h"]["task"]["declaration"] = "True.intro"
        self.plan["nodes"]["h"]["proof"] = "True.intro"
        trial = replay(self.plan, self.state, self.root)
        self.assertEqual(trial["status"], "failed")
        self.assertIn("already present before task source", trial["diagnostic"])

    @unittest.skipUnless(os.environ.get("GOLDBACH_TEST_REPLAY") == "1", "opt-in real Lean / Mathlib")
    def test_real_goldbach_plans(self):
        directory = Path(__file__).resolve().parent.parent / "examples"
        config = json.loads((directory / "arc-watch.json").read_bytes())["desks"][0]
        state = watch_desks.load_initial_desk_state(config, directory)
        root = Path(os.environ["GOLDBACH_LEAN_REPO"]).resolve().parent
        for name, status, remaining in [("finite", "closed_local", []), ("arc", "conditional", ["ha", "hi"])]:
            config = json.loads((directory / (name + "-watch.json")).read_bytes())["desks"][0]
            plan, = watch_desks.load_plans(config, directory)
            good = replay(plan, state, root)
            self.assertEqual((good["status"], good["remaining"]), (status, remaining), good)
            if name == "finite":
                node = plan["nodes"]["bounded"]
                node["goal"] = node["goal"].replace("≤ 98", "≤ 100")
                bad = replay(plan, state, root)
                self.assertEqual(bad["status"], "failed")
                self.assertIn("bounded (line", bad["diagnostic"])
            else:
                waiting = replay(plan, {"tasks": {}}, root)
                self.assertEqual(waiting["status"], "conditional")
                self.assertEqual(waiting["remaining"], ["hf", "ha", "hi"])
