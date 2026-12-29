"""Tests of scripts/agents.py on a throwaway repository with a bare remote (no network)."""
import contextlib, io, json, os, shutil, stat, subprocess, sys, tempfile, unittest
from unittest import mock

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agents.py")
sys.path.insert(0, os.path.dirname(TOOL))
import agents  # noqa: E402


def block(i, paths):
    return {"id": i, "goal": "g", "paths": paths, "depends_on": [], "done": ["d"], "tests": {"static": []}}


CONFIG = {"shared": ["documentation/changelog.d/", "agents/tasks/"],
          "blocks": [block("a", ["a/", "agents/", "tools/x_*"]), block("b", ["b/", "tools/", "documentation/"])]}


def task(i, block_id, status="todo", **kw):
    return dict(id=i, block=block_id, priority=1, status=status, title="t", description="d", **kw)


def remove(path):
    def writable(function, name, _):  # git objects are read-only, which stops rmtree on Windows
        os.chmod(name, stat.S_IWRITE)
        function(name)
    shutil.rmtree(path, onerror=writable)


class Pure(unittest.TestCase):
    def test_longest_pattern_owns(self):
        self.assertEqual(agents.owner(CONFIG, "tools/x_scan.py"), "a")
        self.assertEqual(agents.owner(CONFIG, "tools/y.py"), "b")
        self.assertIsNone(agents.owner(CONFIG, "c/file"))

    def test_problems_report_unowned_files_and_bad_tasks(self):
        bad = dict(task("t1", "nope"), _file="agents/tasks/t1.json")
        found = "\n".join(agents.problems(CONFIG, ["c/file"], {"t1": bad}))
        self.assertIn("no block owns c/file", found)
        self.assertIn("unknown block nope", found)

    def test_problems_reject_task_dependency_cycles(self):
        tasks = {
            "self-loop": dict(task("self-loop", "a", depends_on=["self-loop"]), _file="agents/tasks/self-loop.json"),
            "cyc-a": dict(task("cyc-a", "a", depends_on=["cyc-b"]), _file="agents/tasks/cyc-a.json"),
            "cyc-b": dict(task("cyc-b", "b", depends_on=["cyc-a"]), _file="agents/tasks/cyc-b.json"),
        }
        found = "\n".join(agents.problems(CONFIG, [], tasks))
        self.assertIn("dependency cycle self-loop -> self-loop", found)
        self.assertIn("dependency cycle cyc-a -> cyc-b -> cyc-a", found)

    def test_next_task_waits_for_dependencies(self):
        tasks = {"one": task("one", "a", depends_on=["two"]), "two": task("two", "b")}
        self.assertIsNone(agents.next_task(tasks, "a"))
        tasks["two"]["status"] = "done"
        self.assertEqual(agents.next_task(tasks, "a")["id"], "one")

    def test_checks_summary_handles_empty_and_failures(self):
        self.assertEqual(agents.checks_summary({"statusCheckRollup": None}), "no checks")
        self.assertEqual(agents.checks_summary({"statusCheckRollup": []}), "no checks")
        self.assertEqual(
            agents.checks_summary({"statusCheckRollup": [{"conclusion": "SUCCESS"}, {"conclusion": "SKIPPED"}]}),
            "checks passed",
        )
        self.assertEqual(
            agents.checks_summary({"statusCheckRollup": [{"conclusion": "SUCCESS"}, {"status": "IN_PROGRESS"}]}),
            "checks running",
        )
        self.assertEqual(
            agents.checks_summary({"statusCheckRollup": [{"conclusion": "STARTUP_FAILURE"}]}),
            "checks FAILED",
        )
        self.assertEqual(
            agents.checks_summary({"statusCheckRollup": [{"conclusion": "ACTION_REQUIRED"}]}),
            "checks FAILED",
        )

    def test_brief_text_describes_ready_default_draft_flag_and_ready_cmd(self):
        text = agents.brief_text(CONFIG, "a")
        self.assertIn("ready-for-review PR by default", text)
        self.assertIn("--draft", text)
        self.assertIn("agents.py ready", text)
        self.assertIn("Never merge a pull request.", text)
        self.assertNotIn("draft PR by default", text)


class Provision(unittest.TestCase):
    def test_local_data_is_copied_not_linked(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(remove, tmp)
        source, target = os.path.join(tmp, "main"), os.path.join(tmp, "work")
        os.makedirs(os.path.join(source, "_build", "registry"))
        with open(os.path.join(source, "_build", "registry", "items.txt"), "w") as f:
            f.write("x")
        agents.provision(source, target)
        remove(os.path.join(target, "_build"))
        self.assertTrue(os.path.exists(os.path.join(source, "_build", "registry", "items.txt")))


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(remove, self.tmp)
        self.remote = os.path.join(self.tmp, "remote.git")
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", self.remote)
        seed = self.clone("seed")
        self.write(seed, "agents/blocks.json", json.dumps(CONFIG))
        self.write(seed, "agents/tasks/fix-a.json", json.dumps(task("fix-a", "a")))
        self.write(seed, "agents/tasks/fix-b.json", json.dumps(task("fix-b", "b")))
        self.write(seed, "b/file", "1")
        self.commit(seed, "seed")
        self.git(seed, "push", "-q", "origin", "HEAD:main")

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, stdin=subprocess.DEVNULL)

    def clone(self, name):
        path = os.path.join(self.tmp, name)
        self.git(self.tmp, "clone", "-q", self.remote, path)
        self.git(path, "config", "user.email", "test@example.invalid")
        self.git(path, "config", "user.name", "test")
        self.git(path, "config", "commit.gpgsign", "false")
        return path

    def write(self, repo, name, text):
        full = os.path.join(repo, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, repo, message):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", message)

    def tool(self, repo, *args):
        return subprocess.run([sys.executable, TOOL, *args], cwd=repo, capture_output=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, timeout=120)

    def claimed(self):
        repo = self.clone("one")
        done = self.tool(repo, "claim", "a")
        self.assertEqual(done.returncode, 0, done.stderr)
        return repo, os.path.join(repo, ".claude", "worktrees", "a")

    def test_a_block_is_claimed_once(self):
        other = self.clone("two")          # cloned before the claim: it must still see it
        self.claimed()
        second = self.tool(other, "claim", "a")
        self.assertEqual(second.returncode, 1)
        self.assertIn("already claimed", second.stderr)
        self.assertEqual(self.tool(other, "claim", "b").returncode, 0)

    def test_scope(self):
        _, work = self.claimed()
        self.write(work, "a/new", "1")
        self.write(work, "documentation/changelog.d/fix-a.md", "x")
        self.write(work, "agents/tasks/new-b.json", json.dumps(task("new-b", "b")))
        self.commit(work, "inside")
        ok = self.tool(work, "check-scope")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.write(work, "b/file", "2")
        self.write(work, "agents/tasks/fix-b.json", json.dumps(task("fix-b", "b", notes="edited")))
        # widening touches on the branch itself must not count
        self.write(work, "agents/tasks/fix-a.json", json.dumps(task("fix-a", "a", touches=["b/"])))
        self.commit(work, "outside")
        bad = self.tool(work, "check-scope")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("b/file", bad.stderr)
        self.assertIn("agents/tasks/fix-b.json", bad.stderr)

    def test_release_needs_a_merged_pr_or_a_human(self):
        repo, _ = self.claimed()
        self.assertEqual(self.tool(repo, "release", "a").returncode, 1)
        dropped = self.tool(repo, "release", "a", "--abandon")
        self.assertEqual(dropped.returncode, 0, dropped.stderr)
        self.assertEqual(self.tool(repo, "claim", "a").returncode, 0)

    def test_duplicate_task_id_fails(self):
        repo = self.clone("dup")
        self.write(repo, "agents/tasks/dup-copy.json", json.dumps(task("fix-a", "a")))
        self.commit(repo, "duplicate task id")
        bad = self.tool(repo, "validate")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("duplicate task id 'fix-a'", bad.stderr)

    def test_scope_rejects_foreign_task_trailer(self):
        repo = self.clone("foreign")
        self.write(repo, "agents/tasks/fix-b.json", json.dumps(task("fix-b", "b", touches=["b/"])))
        self.commit(repo, "add touches to fix-b")
        self.git(repo, "push", "-q", "origin", "HEAD:main")
        self.git(repo, "checkout", "-q", "-b", "agent/a", "origin/main")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "claim: fix-b\n\nTask: fix-b")
        self.write(repo, "b/file", "hijacked")
        self.write(repo, "agents/tasks/fix-b.json", json.dumps(task("fix-b", "b", notes="hijacked")))
        self.commit(repo, "attempt foreign task bypass")
        bad = self.tool(repo, "check-scope")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("b/file", bad.stderr)
        self.assertIn("agents/tasks/fix-b.json", bad.stderr)

    def run_cli(self, cwd, argv, prs=None):
        """Run agents.main in-process against real git, intercepting gh CLI calls."""
        gh_calls = []
        real_run = agents.run
        open_list = [] if prs is None else prs

        def fake_run(args, cwd=None, check=True):
            if args and args[0] == "gh":
                gh_calls.append(list(args))
                if args[:3] == ["gh", "pr", "list"]:
                    return subprocess.CompletedProcess(args, 0, stdout=json.dumps(open_list), stderr="")
                if args[:3] == ["gh", "pr", "create"]:
                    return subprocess.CompletedProcess(args, 0, stdout="https://example.invalid/pr/42\n", stderr="")
                if args[:3] == ["gh", "pr", "ready"]:
                    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            return real_run(args, cwd=cwd, check=check)

        stdout, stderr = io.StringIO(), io.StringIO()
        old_cwd = os.getcwd()
        try:
            os.chdir(cwd)
            with mock.patch.object(agents, "run", side_effect=fake_run), \
                 contextlib.redirect_stdout(stdout), \
                 contextlib.redirect_stderr(stderr):
                rc = agents.main(argv)
        finally:
            os.chdir(old_cwd)
        return rc, stdout.getvalue(), stderr.getvalue(), gh_calls

    def prepare_pr_worktree(self, status="todo"):
        _, work = self.claimed()
        self.write(work, "a/change.txt", "hello")
        self.write(work, "documentation/changelog.d/fix-a.md", "fixed a")
        if status != "todo":
            self.write(work, "agents/tasks/fix-a.json", json.dumps(task("fix-a", "a", status=status)))
        self.commit(work, "change a")
        return work

    def test_pr_creates_ready_by_default(self):
        work = self.prepare_pr_worktree()
        rc, out, err, gh_calls = self.run_cli(work, ["pr"], prs=[])
        self.assertEqual(rc, 0, err)
        self.assertIn("https://example.invalid/pr/42", out)
        creates = [c for c in gh_calls if c[:3] == ["gh", "pr", "create"]]
        self.assertEqual(len(creates), 1)
        self.assertNotIn("--draft", creates[0])

    def test_pr_draft_flag_passes_draft(self):
        work = self.prepare_pr_worktree()
        rc, _, err, gh_calls = self.run_cli(work, ["pr", "--draft"], prs=[])
        self.assertEqual(rc, 0, err)
        creates = [c for c in gh_calls if c[:3] == ["gh", "pr", "create"]]
        self.assertEqual(len(creates), 1)
        self.assertIn("--draft", creates[0])

    def test_pr_blocked_task_auto_passes_draft(self):
        work = self.prepare_pr_worktree(status="blocked")
        rc, _, err, gh_calls = self.run_cli(work, ["pr"], prs=[])
        self.assertEqual(rc, 0, err)
        creates = [c for c in gh_calls if c[:3] == ["gh", "pr", "create"]]
        self.assertEqual(len(creates), 1)
        self.assertIn("--draft", creates[0])

    def test_pr_promotes_existing_draft_when_ready(self):
        work = self.prepare_pr_worktree()
        draft_pr = [{"number": 7, "headRefName": "agent/a", "url": "https://example.invalid/pr/7",
                     "isDraft": True, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, out, err, gh_calls = self.run_cli(work, ["pr"], prs=draft_pr)
        self.assertEqual(rc, 0, err)
        self.assertIn("ready https://example.invalid/pr/7", out)
        self.assertIn(["gh", "pr", "ready", "https://example.invalid/pr/7"], gh_calls)
        self.assertFalse(any(c[:3] == ["gh", "pr", "create"] for c in gh_calls))

    def test_pr_keeps_existing_draft_with_flag_or_blocked_task(self):
        work = self.prepare_pr_worktree()
        draft_pr = [{"number": 8, "headRefName": "agent/a", "url": "https://example.invalid/pr/8",
                     "isDraft": True, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, out, err, gh_calls = self.run_cli(work, ["pr", "--draft"], prs=draft_pr)
        self.assertEqual(rc, 0, err)
        self.assertIn("updated https://example.invalid/pr/8", out)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

        self.write(work, "agents/tasks/fix-a.json", json.dumps(task("fix-a", "a", status="blocked")))
        self.commit(work, "mark blocked")
        rc, out, err, gh_calls = self.run_cli(work, ["pr"], prs=draft_pr)
        self.assertEqual(rc, 0, err)
        self.assertIn("updated https://example.invalid/pr/8", out)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

    def test_ready_promotes_draft_pr(self):
        work = self.prepare_pr_worktree()
        draft_pr = [{"number": 9, "headRefName": "agent/a", "url": "https://example.invalid/pr/9",
                     "isDraft": True, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, out, err, gh_calls = self.run_cli(work, ["ready"], prs=draft_pr)
        self.assertEqual(rc, 0, err)
        self.assertIn("ready https://example.invalid/pr/9", out)
        self.assertIn(["gh", "pr", "ready", "https://example.invalid/pr/9"], gh_calls)

    def test_ready_refuses_blocked_task(self):
        work = self.prepare_pr_worktree(status="blocked")
        draft_pr = [{"number": 10, "headRefName": "agent/a", "url": "https://example.invalid/pr/10",
                     "isDraft": True, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, _, err, gh_calls = self.run_cli(work, ["ready"], prs=draft_pr)
        self.assertEqual(rc, 1)
        self.assertIn("blocked", err)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

    def test_ready_fails_when_no_open_pr(self):
        work = self.prepare_pr_worktree()
        rc, _, err, gh_calls = self.run_cli(work, ["ready"], prs=[])
        self.assertEqual(rc, 1)
        self.assertIn("no open pull request", err)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

    def test_ready_reports_already_ready_pr(self):
        work = self.prepare_pr_worktree()
        ready_pr = [{"number": 11, "headRefName": "agent/a", "url": "https://example.invalid/pr/11",
                     "isDraft": False, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, out, err, gh_calls = self.run_cli(work, ["ready"], prs=ready_pr)
        self.assertEqual(rc, 0, err)
        self.assertIn("already ready https://example.invalid/pr/11", out)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

    def test_ready_refuses_when_tests_or_scope_fail(self):
        work = self.prepare_pr_worktree()
        cfg = json.loads(json.dumps(CONFIG))
        cfg["blocks"][0]["tests"]["static"] = [f'"{sys.executable}" -c "raise SystemExit(1)"']
        self.write(work, "agents/blocks.json", json.dumps(cfg))
        self.commit(work, "failing test")
        draft_pr = [{"number": 12, "headRefName": "agent/a", "url": "https://example.invalid/pr/12",
                     "isDraft": True, "isCrossRepository": False, "statusCheckRollup": []}]
        rc, _, err, gh_calls = self.run_cli(work, ["ready"], prs=draft_pr)
        self.assertEqual(rc, 1)
        self.assertIn("tests failed", err)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))

        self.write(work, "b/file", "out of scope")
        self.commit(work, "scope break")
        rc, _, err, gh_calls = self.run_cli(work, ["ready"], prs=draft_pr)
        self.assertEqual(rc, 1)
        self.assertIn("b/file", err)
        self.assertFalse(any(c[:3] == ["gh", "pr", "ready"] for c in gh_calls))


if __name__ == "__main__":
    unittest.main()
