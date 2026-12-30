#!/usr/bin/env python3
"""Coordination tool for the AI agents working on this repository (rules: CONTRIBUTING.md).

  python scripts/agents.py status                 blocks, claims, tasks and open PRs
  python scripts/agents.py brief <block>          launch prompt for an agent on that block
  python scripts/agents.py claim <block> [task]   lock the block and create its worktree
  python scripts/agents.py test [block] [--local] run the block's tests
  python scripts/agents.py pr [--draft]           check, test, push and open a PR (ready by default; --draft for WIP/blocked)
  python scripts/agents.py ready                  check, test and mark the branch's open PR ready for review
  python scripts/agents.py release <block>        remove the lock after the PR was merged
  python scripts/agents.py validate | owner <path>... | check-scope --base <ref> | changelog

Shared state lives on the git remote: the branch agent/<block> is the lock on a block (one agent at a time), tasks are
one file each in agents/tasks/, and everything else is read from the open pull requests. Nothing here merges.
"""
import argparse, collections, json, os, shlex, shutil, subprocess, sys, tempfile, uuid

PREFIX = "agent/"
TASKS = "agents/tasks/"
STATUSES = ("todo", "blocked", "done")


class Fail(Exception):
    pass


def run(args, cwd=None, check=True):
    timeout = 30 if args and args[0] == "gh" else 120
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        msg = f"{' '.join(args)}\ntimed out after {timeout}s"
        if check:
            raise Fail(msg)
        return subprocess.CompletedProcess(args, 124, "", msg)
    if check and p.returncode:
        raise Fail(f"{' '.join(args)}\n{(p.stderr or p.stdout).strip()}")
    return p


def run_bytes(args, cwd=None, check=True, input_bytes=None, timeout=120):
    try:
        p = subprocess.run(args, cwd=cwd, input=input_bytes, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        msg = f"{' '.join(args)}\ntimed out after {timeout}s"
        if check:
            raise Fail(msg)
        return subprocess.CompletedProcess(args, 124, b"", msg.encode("utf-8"))
    if check and p.returncode:
        err = (p.stderr or p.stdout).decode("utf-8", "replace").strip()
        raise Fail(f"{' '.join(args)}\n{err}")
    return p


def git(*args, cwd=None, check=True):
    return run(["git", "-c", "core.quotepath=false", *args], cwd, check).stdout


def root():
    return git("rev-parse", "--show-toplevel").strip()


def main_checkout():
    """The first worktree listed is the main one, where the game data (mods/, _build/) lives."""
    return git("worktree", "list", "--porcelain").splitlines()[0].split(" ", 1)[1]


def load_config(path=None):
    with open(path or os.path.join(root(), "agents", "blocks.json"), encoding="utf-8") as f:
        return json.load(f)


def block_of(cfg, block_id):
    for b in cfg["blocks"]:
        if b["id"] == block_id:
            return b
    raise Fail(f"unknown block '{block_id}' (known: {', '.join(b['id'] for b in cfg['blocks'])})")


def matches(path, pattern):
    """'dir/' is a directory, 'name*' a file name prefix, anything else one file."""
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    return path == pattern


class _OwnerIndex:
    """Compiled longest-prefix owner lookup matching owner(cfg, path) semantics exactly."""

    def __init__(self, cfg):
        self.exact = {}   # path -> (score, order, block_id)
        self.dirs = {}    # 'dir/' -> (score, order, block_id)
        self.globs = []   # (score, order, match_prefix, block_id) sorted by (-score, order)
        order = 0
        for b in cfg["blocks"]:
            bid = b["id"]
            for pat in b["paths"]:
                score = len(pat.rstrip("*"))
                if pat.endswith("/"):
                    prev = self.dirs.get(pat)
                    if prev is None or score > prev[0]:
                        self.dirs[pat] = (score, order, bid)
                elif pat.endswith("*"):
                    self.globs.append((score, order, pat[:-1], bid))
                else:
                    prev = self.exact.get(pat)
                    if prev is None or score > prev[0]:
                        self.exact[pat] = (score, order, bid)
                order += 1
        self.globs.sort(key=lambda item: (-item[0], item[1]))

    def owner(self, path):
        best = self.exact.get(path)
        pos = path.rfind("/")
        while pos != -1:
            hit = self.dirs.get(path[:pos + 1])
            if hit is not None and (best is None or (hit[0], -hit[1]) > (best[0], -best[1])):
                best = hit
            pos = path.rfind("/", 0, pos)
        for score, order, prefix, bid in self.globs:
            if best is not None and (score < best[0] or (score == best[0] and order > best[1])):
                break
            if path.startswith(prefix):
                best = (score, order, bid)
                break
        return best[2] if best is not None else None


def owner(cfg, path, _index=None):
    """The block with the longest matching pattern, or None."""
    if _index is not None:
        return _index.owner(path)
    return _OwnerIndex(cfg).owner(path)


def read_tasks(ref=None):
    """Tasks from the working tree, or as committed at ref. Returns {id: task}."""
    out = {}
    if ref:
        names = [n for n in git("ls-tree", "-r", "--name-only", "-z", ref, "--", TASKS).split("\0")
                 if n and n.endswith(".json")]
        texts = []
        if names:
            batch_in = "".join(f"{ref}:{n}\n" for n in names).encode("utf-8")
            buf = run_bytes(["git", "-c", "core.quotepath=false", "cat-file", "--batch"],
                            input_bytes=batch_in).stdout
            pos = 0
            for name in names:
                nl = buf.find(b"\n", pos)
                if nl == -1:
                    raise Fail(f"{name}: truncated git cat-file output")
                hdr = buf[pos:nl].decode("utf-8", "replace").split()
                pos = nl + 1
                if len(hdr) < 3 or hdr[1] != "blob":
                    raise Fail(f"{name}: missing blob at {ref}")
                size = int(hdr[2])
                end = pos + size
                if end >= len(buf) or buf[end:end + 1] != b"\n":
                    raise Fail(f"{name}: truncated blob at {ref}")
                texts.append((name, buf[pos:end].decode("utf-8", "replace")))
                pos = end + 1
    else:
        folder = os.path.join(root(), TASKS)
        texts = []
        for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if n.endswith(".json"):
                try:
                    with open(os.path.join(folder, n), encoding="utf-8") as f:
                        texts.append((TASKS + n, f.read()))
                except OSError as e:
                    raise Fail(f"{TASKS + n}: {e}")
    for name, text in texts:
        try:
            t = json.loads(text)
        except ValueError as e:
            raise Fail(f"{name}: {e}")
        tid = t.get("id", name)
        if tid in out:
            raise Fail(f"duplicate task id '{tid}' in {out[tid]['_file']} and {name}")
        t["_file"] = name
        out[tid] = t
    return out


def problems(cfg, files, tasks):
    errors = []
    ids = [b["id"] for b in cfg["blocks"]]
    id_counts = collections.Counter(ids)
    id_set = set(id_counts)
    errors += [f"block id repeated: {i}" for i, n in id_counts.items() if n > 1]
    for b in cfg["blocks"]:
        errors += [f"block {b['id']}: unknown dependency {d}" for d in b["depends_on"] if d not in id_set]
        errors += [f"block {b['id']}: missing {k}" for k in ("goal", "paths", "done", "tests") if not b.get(k)]
    index = _OwnerIndex(cfg)
    unowned = [f for f in files if not index.owner(f)]
    errors += [f"no block owns {f}" for f in unowned[:20]]
    if len(unowned) > 20:
        errors.append(f"... and {len(unowned) - 20} more unowned files")
    for tid, t in tasks.items():
        if t["_file"] != f"{TASKS}{tid}.json":
            errors.append(f"{t['_file']}: file name must be <id>.json")
        if t.get("block") not in id_set:
            errors.append(f"task {tid}: unknown block {t.get('block')}")
        if t.get("status") not in STATUSES:
            errors.append(f"task {tid}: status must be one of {', '.join(STATUSES)}")
        errors += [f"task {tid}: unknown dependency {d}" for d in t.get("depends_on", []) if d not in tasks]
        errors += [f"task {tid}: missing {k}" for k in ("title", "description", "priority") if not t.get(k)]
    state = {}  # 1 = visiting, 2 = done

    def visit(tid, trail):
        state[tid] = 1
        for dep in tasks[tid].get("depends_on", []):
            if dep not in tasks:
                continue
            if state.get(dep) == 1:
                cycle = trail[trail.index(dep):] + [dep]
                errors.append(f"task {tid}: dependency cycle {' -> '.join(cycle)}")
            elif state.get(dep) is None:
                visit(dep, trail + [dep])
        state[tid] = 2

    for tid in sorted(tasks):
        if state.get(tid) is None:
            visit(tid, [tid])
    return errors


def next_task(tasks, block_id):
    ready = [t for t in tasks.values()
             if t["block"] == block_id and t["status"] == "todo"
             and all(tasks.get(d, {}).get("status") == "done" for d in t.get("depends_on", []))]
    return min(ready, key=lambda t: (t["priority"], t["id"]), default=None)


def claim_task_id(base, head="HEAD"):
    """The Task: trailer of the oldest commit on the branch: the claim."""
    log = git("log", "--reverse", "--format=%(trailers:key=Task,valueonly)", f"{base}..{head}")
    return next((l.strip() for l in log.splitlines() if l.strip()), None)


def scope_errors(cfg, base, branch, head="HEAD"):
    if not branch.startswith(PREFIX):
        raise Fail(f"'{branch}' is not an agent branch")
    block_id = branch[len(PREFIX):].split("/")[0]
    block_of(cfg, block_id)
    merge_base = git("merge-base", base, head).strip()
    base_tasks = read_tasks(merge_base)          # never the branch's own copy: a PR cannot widen its own scope
    task_id = claim_task_id(merge_base, head)
    claimed = base_tasks.get(task_id)
    # Only a task owned by this block on the base branch can grant extra touches.
    touches = claimed.get("touches", []) if claimed and claimed.get("block") == block_id else []
    diff = git("diff", "--name-status", "--no-renames", "-z", merge_base, head).split("\0")
    index = _OwnerIndex(cfg)
    errors = []
    for state, path in zip(diff[::2], diff[1::2]):
        if path.startswith(TASKS):
            if not path.endswith(".json"):
                errors.append(f"{path}: task files under {TASKS} must end with .json")
                continue
            tid = os.path.basename(path)[:-5]
            if state == "A" or base_tasks.get(tid, {}).get("block") == block_id:
                continue
            errors.append(f"{path}: task of another block")
        elif any(matches(path, p) for p in cfg["shared"]):
            continue
        else:
            own = index.owner(path)
            if own != block_id and not any(matches(path, p) for p in touches):
                errors.append(f"{path}: belongs to block '{own}', not '{block_id}'")
    return errors


def fetch():
    git("fetch", "--quiet", "--prune", "origin")


def claims():
    """{block id: remote branch} for every lock."""
    out = git("for-each-ref", "--format=%(refname:short)", f"refs/remotes/origin/{PREFIX}")
    return {r.split("/", 2)[2]: r for r in out.splitlines()}


def open_prs():
    try:
        p = run(["gh", "pr", "list", "--state", "open", "--limit", "500", "--json",
                 "number,headRefName,url,isDraft,isCrossRepository,statusCheckRollup"], check=False)
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return None
    if p.returncode:
        return None
    try:
        items = json.loads(p.stdout)
    except ValueError:
        return None
    # A pull request from a fork may use any branch name; only branches of this repository are claims.
    return {pr["headRefName"]: pr for pr in items if not pr["isCrossRepository"]}


def checks_summary(pr):
    states = [c.get("conclusion") or c.get("state") or c.get("status") for c in (pr.get("statusCheckRollup") or [])]
    if any(s in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE") for s in states):
        return "checks FAILED"
    if not states:
        return "no checks"
    return "checks passed" if all(s in ("SUCCESS", "SKIPPED", "NEUTRAL") for s in states) else "checks running"


def cmd_status(cfg, a):
    fetch()
    locks, prs, tasks = claims(), open_prs(), read_tasks("origin/main")
    if prs is None:
        print("(gh unavailable or failed: pull requests not shown)")
    for b in cfg["blocks"]:
        ref = locks.get(b["id"])
        print(f"\n## {b['id']}: {'CLAIMED' if ref else 'free'}  (depends on: {', '.join(b['depends_on']) or '-'})")
        view = dict(tasks)
        if ref:
            view.update(read_tasks(ref))  # the claimant's pushed notes and statuses
            active = claim_task_id("origin/main", ref)
            pr = (prs or {}).get(PREFIX + b["id"])
            print(f"  working on: {active or '(merged or unknown)'}"
                  + (f"  PR {pr['url']} {'draft, ' if pr['isDraft'] else ''}{checks_summary(pr)}" if pr else "  no PR yet"))
        for t in sorted(view.values(), key=lambda t: (t["priority"], t["id"])):
            if t["block"] != b["id"] or (t["status"] == "done" and not a.all):
                continue
            waiting = [d for d in t.get("depends_on", []) if view.get(d, {}).get("status") != "done"]
            print(f"  [{t['status']}] P{t['priority']} {t['id']}: {t['title']}"
                  + (f"  (waits for {', '.join(waiting)})" if waiting else "")
                  + (f"\n      note: {t['notes']}" if t.get("notes") else ""))


def brief_text(cfg, block_id):
    b = block_of(cfg, block_id)
    return (f"You are the agent for block '{block_id}' of this repository. Goal of the block: {b['goal']}\n"
            f"First read CONTRIBUTING.md completely and follow it. Then run `python scripts/agents.py status`, "
            f"claim your block with `python scripts/agents.py claim {block_id}`, work only in the worktree it prints, "
            f"and finish with `python scripts/agents.py pr` (opens a ready-for-review PR by default once checks pass, "
            f"or promotes an existing draft; pass `--draft` only for WIP/incomplete work, and `blocked` tasks are kept "
            f"draft automatically). To mark an existing draft PR ready after checks pass, run "
            f"`python scripts/agents.py ready`. If no task is ready, look for bugs, security problems or "
            f"debt inside your block and add a task file for what you find. Never merge a pull request.")


def cmd_claim(cfg, a):
    block_of(cfg, a.block)
    fetch()
    if a.block in claims():
        raise Fail(f"block '{a.block}' is already claimed (branch agent/{a.block}); see `status`, pick another block")
    tasks = read_tasks("origin/main")
    task = tasks.get(a.task) if a.task else next_task(tasks, a.block)
    if a.task and (not task or task["block"] != a.block or task["status"] != "todo"):
        raise Fail(f"'{a.task}' is not an open task of block '{a.block}' on origin/main")
    # With no ready task the agent may still claim the block, to look for work (CONTRIBUTING.md, continuous improvement).
    task_id = task["id"] if task else f"{a.block}-review"
    branch = PREFIX + a.block
    where = os.path.join(main_checkout(), ".claude", "worktrees", a.block)
    git("worktree", "add", "--quiet", "-b", branch, where, "origin/main")
    try:
        # The random id makes two claims different commits, so the second push is rejected instead of "up to date".
        git("commit", "--quiet", "--allow-empty", "-m", f"claim: {task_id}\n\nTask: {task_id}\nClaim-Id: {uuid.uuid4()}",
            cwd=where)
        push = run(["git", "push", "--quiet", f"--force-with-lease=refs/heads/{branch}:", "-u", "origin", branch],
                   where, check=False)
        if push.returncode:
            detail = (push.stderr or push.stdout).strip()
            raise Fail(f"could not claim '{a.block}', another agent was first or the push failed:\n{detail}")
    except BaseException:
        if os.path.isdir(where):
            run(["git", "worktree", "remove", "--force", where], check=False)
        run(["git", "branch", "-D", branch], check=False)
        raise
    print(f"claimed '{a.block}' for task {task_id}\nworktree: {where}")
    if task:
        print(f"{task['title']}\n{task['description']}")


# Ignored files the local tests need and a fresh worktree lacks. Copies, never links: a link would let a cleanup or a
# download in the worktree delete or overwrite the files of the main checkout.
LOCAL_DATA = (
    "_build/registry",
    "modsrc/oalgocraft-core/gradle/wrapper/gradle-wrapper.jar",
    "modsrc/oalgocraft-client/gradle/wrapper/gradle-wrapper.jar",
    "port/mods-src/oalgocraft-core/gradle/wrapper/gradle-wrapper.jar",
    "port/mods-src/oalgocraft-client/gradle/wrapper/gradle-wrapper.jar",
    "port/mods-src/oalgocraft-port-compat/gradle/wrapper/gradle-wrapper.jar",
    "port/mods-src/oalgomind/gradle/wrapper/gradle-wrapper.jar",
    "port/mods-src/techoptimizer/gradle/wrapper/gradle-wrapper.jar",
)


def provision(source, target):
    for name in LOCAL_DATA:
        src, dst = os.path.join(source, name), os.path.join(target, name)
        if os.path.exists(src) and not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, dst)


def run_tests(cfg, block_id, local=False):
    if local:
        provision(main_checkout(), root())
    tests = block_of(cfg, block_id)["tests"]
    results = []
    for cmd in tests.get("static", []) + (tests.get("local", []) if local else []):
        real = cmd.replace("{main}", main_checkout())
        print(f"$ {cmd}", flush=True)
        # Avoid cmd.exe outer-quote stripping on Windows when both sys.executable and an argument are quoted.
        if real.startswith("python ") and not any(ch in real for ch in "|&;<>"):
            try:
                argv = [sys.executable, *shlex.split(real[7:], posix=(os.name != "nt"))]
                if os.name == "nt":
                    argv = [arg[1:-1] if len(arg) >= 2 and arg[0] == arg[-1] == '"' else arg for arg in argv]
            except ValueError:
                real = f'"{sys.executable}" {real[7:]}'
                ok = subprocess.run(real, shell=True, cwd=root()).returncode == 0
            else:
                ok = subprocess.run(argv, cwd=root()).returncode == 0
        else:
            if real.startswith("python "):
                real = f'"{sys.executable}" {real[7:]}'
            ok = subprocess.run(real, shell=True, cwd=root()).returncode == 0
        results.append((cmd, ok))
    return results


def current_block():
    branch = git("branch", "--show-current").strip()
    if not branch.startswith(PREFIX):
        raise Fail(f"not on an agent branch (current: '{branch}')")
    return branch[len(PREFIX):].split("/")[0], branch


def cmd_test(cfg, a):
    block_id = a.block or current_block()[0]
    failed = [c for c, ok in run_tests(cfg, block_id, a.local) if not ok]
    if failed:
        raise Fail("tests failed: " + "; ".join(failed))
    print("tests passed")
    manual = block_of(cfg, block_id)["tests"].get("local", [])
    if manual and not a.local:
        print("local tests not run (need game data, `test --local`): " + "; ".join(manual))


def verify_branch(cfg, block_id, branch, test_failure_msg="tests failed, no pull request", block_if_blocked=False):
    if git("status", "--porcelain").strip():
        raise Fail("commit your changes first (git status is not clean)")
    fetch()
    tasks = read_tasks()
    errors = scope_errors(cfg, "origin/main", branch) + problems(cfg, git("ls-files", cwd=root()).splitlines(), tasks)
    if errors:
        raise Fail("\n".join(errors))
    changed = [f for f in git("diff", "--name-only", "-z", "origin/main...HEAD").split("\0") if f]
    if not changed:
        raise Fail("nothing to propose")
    if not any(f.startswith("documentation/changelog.d/") for f in changed):
        raise Fail("add a changelog fragment: documentation/changelog.d/<task-id>.md")
    task_id = claim_task_id("origin/main") or f"{block_id}-review"
    task = tasks.get(task_id, {})
    if block_if_blocked and task.get("status") == "blocked":
        raise Fail(f"task '{task_id}' is blocked; cannot mark pull request ready")
    results = run_tests(cfg, block_id)
    if not all(ok for _, ok in results):
        raise Fail(test_failure_msg)
    return changed, results, task_id, task


def cmd_pr(cfg, a):
    block_id, branch = current_block()
    if not shutil.which("gh"):
        raise Fail("gh is not installed or not on PATH")
    changed, results, task_id, task = verify_branch(cfg, block_id, branch)
    is_draft = a.draft or task.get("status") == "blocked"
    index = _OwnerIndex(cfg)
    outside = [f for f in changed if index.owner(f) not in (block_id, None) and not f.startswith(TASKS)
               and not any(matches(f, p) for p in cfg["shared"])]
    body = "\n".join(
        [f"## Block\n\n`{block_id}`", f"\n## Task\n\n`{task_id}`: {task.get('title', 'block review')}",
         "\n## Changes\n", git("log", "--reverse", "--format=- %s", "origin/main..HEAD").strip(),
         "\n## Tests\n", "\n".join(f"- [x] `{c}`" for c, _ in results),
         "\n".join(f"- [ ] `{c}` (local, needs game data)" for c in block_of(cfg, block_id)["tests"].get("local", [])),
         "\n## Paths of other blocks\n", "\n".join(f"- `{f}`" for f in outside) or "None.",
         f"\n{task.get('notes', '')}"])
    git("push", "--quiet", "-u", "origin", branch)
    prs = open_prs()
    if prs and branch in prs:
        pr = prs[branch]
        if pr.get("isDraft") and not is_draft:
            run(["gh", "pr", "ready", pr["url"]])
            print(f"ready {pr['url']}")
        else:
            print(f"updated {pr['url']}")
        return
    title = f"[{block_id}] {task.get('title', task_id)}"
    body_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="\n") as bf:
            body_path = bf.name
            bf.write(body)
        cmd = ["gh", "pr", "create"]
        if is_draft:
            cmd.append("--draft")
        cmd += ["--base", "main", "--head", branch, "--title", title, "--body-file", body_path]
        print(run(cmd).stdout.strip())
    finally:
        if body_path and os.path.exists(body_path):
            os.unlink(body_path)


def cmd_ready(cfg, a):
    block_id, branch = current_block()
    verify_branch(cfg, block_id, branch, test_failure_msg="tests failed, cannot mark pull request ready",
                  block_if_blocked=True)
    prs = open_prs()
    if prs is None:
        raise Fail("gh is not available or failed to list pull requests")
    if branch not in prs:
        raise Fail(f"no open pull request for branch '{branch}'")
    pr = prs[branch]
    if not pr.get("isDraft"):
        print(f"already ready {pr['url']}")
        return
    run(["gh", "pr", "ready", pr["url"]])
    print(f"ready {pr['url']}")


def cmd_release(cfg, a):
    block_of(cfg, a.block)
    fetch()
    branch, ref = PREFIX + a.block, claims().get(a.block)
    if not ref:
        raise Fail(f"block '{a.block}' is not claimed")
    tip = git("rev-parse", ref).strip()
    if not a.abandon:
        p = run(["gh", "pr", "list", "--state", "merged", "--limit", "100", "--head", branch, "--json", "headRefOid"],
                check=False)
        try:
            merged = json.loads(p.stdout) if p.returncode == 0 else []
        except ValueError:
            merged = []
        if p.returncode or tip not in [x.get("headRefOid") for x in merged if isinstance(x, dict)]:
            raise Fail(f"no merged PR contains {branch} at {tip[:7]}. A human can drop the work with --abandon")
    where = os.path.join(main_checkout(), ".claude", "worktrees", a.block)
    if os.path.isdir(where):
        git("worktree", "remove", where)  # refuses if the worktree has uncommitted work
    git("branch", "-D", branch, check=False)
    git("push", "--quiet", f"--force-with-lease=refs/heads/{branch}:{tip}", "origin", f":{branch}")
    print(f"released '{a.block}'")


def cmd_changelog(cfg, a):
    folder = os.path.join(root(), "documentation", "changelog.d")
    if not os.path.isdir(folder):
        print("no fragments")
        return
    names = sorted(n for n in os.listdir(folder) if n.endswith(".md") and n != "README.md")
    if not names:
        print("no fragments")
        return
    parts = []
    for n in names:
        with open(os.path.join(folder, n), encoding="utf-8") as f:
            parts.append(f.read().strip())
    changelog = os.path.join(root(), "documentation", "CHANGELOG.md")
    existing = ""
    if os.path.isfile(changelog):
        with open(changelog, encoding="utf-8") as f:
            existing = f.read()
    sep = ("\n" if existing.endswith("\n") else "\n\n") if existing else ""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=os.path.dirname(changelog), delete=False,
                                         encoding="utf-8", newline="\n") as f:
            tmp_path = f.name
            f.write(existing + sep + "\n\n".join(parts) + "\n")
        os.replace(tmp_path, changelog)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
    for n in names:
        os.remove(os.path.join(folder, n))
    print(f"folded {len(names)} fragment(s) into documentation/CHANGELOG.md")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="blocks.json to use (CI passes the one of the base branch)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").add_argument("--all", action="store_true", help="include done tasks")
    sub.add_parser("validate")
    sub.add_parser("owner").add_argument("paths", nargs="+")
    sub.add_parser("brief").add_argument("block")
    c = sub.add_parser("claim")
    c.add_argument("block")
    c.add_argument("task", nargs="?")
    c = sub.add_parser("test")
    c.add_argument("block", nargs="?")
    c.add_argument("--local", action="store_true")
    c = sub.add_parser("check-scope")
    c.add_argument("--base", default="origin/main")
    c.add_argument("--branch")
    c = sub.add_parser("pr", help="check, test, push and open a PR (ready by default; --draft for WIP/blocked)")
    c.add_argument("--draft", action="store_true", help="open or keep the PR as a draft (WIP or incomplete work)")
    sub.add_parser("ready", help="check, test and mark the branch's open PR ready for review")
    c = sub.add_parser("release")
    c.add_argument("block")
    c.add_argument("--abandon", action="store_true", help="drop an unmerged claim (a human decision)")
    sub.add_parser("changelog")
    a = ap.parse_args(argv)
    COMMANDS = {
        "status": cmd_status,
        "claim": cmd_claim,
        "test": cmd_test,
        "pr": cmd_pr,
        "ready": cmd_ready,
        "release": cmd_release,
        "changelog": cmd_changelog,
    }
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        cfg = load_config(a.config)
        if a.cmd == "validate":
            tasks = read_tasks()
            errors = problems(cfg, git("ls-files", cwd=root()).splitlines(), tasks)
            if errors:
                raise Fail("\n".join(errors))
            print(f"ok: {len(cfg['blocks'])} blocks, {len(tasks)} tasks, every tracked file has one owner")
        elif a.cmd == "owner":
            index = _OwnerIndex(cfg)
            for p in a.paths:
                print(f"{p}: {index.owner(p.replace(chr(92), '/').removeprefix('./'))}")
        elif a.cmd == "brief":
            print(brief_text(cfg, a.block))
        elif a.cmd == "check-scope":
            branch = a.branch or git("branch", "--show-current").strip()
            if not branch.startswith(PREFIX):
                print(f"'{branch}' is not an agent branch: nothing to check")
                return 0
            errors = scope_errors(cfg, a.base, branch)
            if errors:
                raise Fail("\n".join(errors))
            print("scope ok")
        else:
            COMMANDS[a.cmd](cfg, a)
    except Fail as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
