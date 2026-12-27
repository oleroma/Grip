"""Build numbers and releases: build-number, release-notes, update-latest, prune-releases and
upload-build. All but upload-build use git and GitHub only, so they also run in CI (fallback.yml,
prune.yml)."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from fnmatch import fnmatchcase
from pathlib import Path

NUMBER_TRIES = 5
NOTES_LOOKBACK = 20
NOTES_MAX_LINES = 30
RECORD_WAIT_SECONDS = 30
# The repo these helpers work on: the one holding this pipeline, or PIPE_REPO, which Pipe sets when
# it asks its own (newest) copy about another repo (info, repo-settings).
REPO = Path(os.environ.get("PIPE_REPO") or Path(__file__).resolve().parent.parent.parent)


def sh(*args, check=False, quiet=False):
    """Runs a program in the repo; its output goes to stderr unless captured. Returns (rc, stdout)."""
    p = subprocess.run([str(a) for a in args], cwd=str(REPO), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if not quiet and p.stderr.strip():
        print(p.stderr.rstrip(), file=sys.stderr)
    if check and p.returncode != 0:
        print(f"{args[0]} {args[1]} failed: {p.stderr.strip()}", file=sys.stderr)
        sys.exit(1)
    return p.returncode, p.stdout


def api(path, method=None, fields=None, paginate=False):
    args = ["gh", "api"] + (["-X", method] if method else []) + [path]
    for k, v in (fields or {}).items():
        args += ["-f", f"{k}={v}"]
    if paginate:
        args.append("--paginate")
    rc, out = sh(*args, quiet=True)
    if rc != 0:
        return None
    out = out.strip()
    if not out:
        return {}
    if paginate:
        # --paginate prints one JSON array per page.
        return [x for page in re.split(r"(?<=\])\s*(?=\[)", out) for x in json.loads(page)]
    return json.loads(out)


def slug():
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    return parse_slug(sh("git", "remote", "get-url", "origin")[1])


def parse_slug(url):
    """owner/repo from a remote's address."""
    m = re.search(r"[:/]([^/:]+/[^/]+)$", re.sub(r"\.git$", "", url.strip()))
    return m.group(1) if m else ""


def build_tags():
    """[(n, sha)] of the build/<n> tags on GitHub, newest first."""
    return parse_tags(sh("git", "ls-remote", "--tags", "origin", "refs/tags/build/*")[1])


def parse_tags(out):
    """[(n, sha)] from git ls-remote's lines, newest first."""
    tags = []
    for line in out.splitlines():
        m = re.match(r"^([0-9a-f]+)\s+refs/tags/build/([0-9]+)$", line)
        if m:
            tags.append((int(m.group(2)), m.group(1)))
    return sorted(tags, reverse=True)


def on_main(sha):
    return sh("git", "merge-base", "--is-ancestor", sha, "origin/main", quiet=True)[0] == 0


def draft_builds(rels):
    """{n: release} of the draft releases named build/<n> in rels: the CI builds of a repo with
    .agents/hooks/local-builds. A draft has no git tag; its target_commitish is the commit it was built from."""
    named = ((re.match(r"^build/(\d+)$", r["tag_name"]), r) for r in rels if r.get("draft"))
    return {int(m.group(1)): r for m, r in named if m}


def artifact_builds(s):
    """{n: build} of the APKs CI kept as artifacts (fallback.yml), each in the shape of a release, or None
    when GitHub didn't answer. An artifact counts only when it's named exactly like its APK
    (swipely-0.1-419.apk) and the repo's own code made it: a fork's run could give one any name."""
    answer = api(f"repos/{s}/actions/artifacts?per_page=100")
    if not isinstance(answer, dict) or "artifacts" not in answer:
        return None
    found = {}
    for a in answer["artifacts"]:
        m = re.match(r"^.+?-(\d+(?:\.\d+)+(?:-\d+)?)\.apk$", a["name"])
        run = a.get("workflow_run") or {}
        if not m or a.get("expired") or run.get("head_repository_id") != run.get("repository_id"):
            continue
        page = f"https://github.com/{s}/actions/runs/{run.get('id')}"
        # GitHub lists the newest first: a build kept twice counts as its newer artifact.
        found.setdefault(int(re.search(r"\d+$", m.group(1)).group()), {
            "name": m.group(1), "html_url": page, "target_commitish": run.get("head_sha", ""),
            "artifact": a["id"], "run": run.get("id"), "created_at": a.get("created_at", ""),
            "assets": [{"name": a["name"], "browser_download_url": f"{page}/artifacts/{a['id']}"}]})
    return found


# How many of the newest draft builds prune-releases always keeps, to compare them.
KEPT_DRAFTS = 3


# build-number

def build_number(_args):
    """Prints the repo's next build number and claims it by pushing a build/<n> tag on HEAD, so two
    builds never get the same number."""
    for _ in range(NUMBER_TRIES):
        n = max((n for n, _ in build_tags()), default=0) + 1
        if sh("git", "push", "-q", "origin", f"HEAD:refs/tags/build/{n}")[0] == 0:
            print(n)
            return 0
    print(f"Couldn't claim a build number on GitHub after {NUMBER_TRIES} tries.", file=sys.stderr)
    return 1


# release-notes

def release_notes(args):
    """Prints a build's pre-release notes: "What's new since build <m>", one line per commit since
    the newest earlier build this build contains (merges, "Start <feature>" and rules-sync commits
    left out), "Other: " commits under "Other features", then the footer line."""
    sha, n = args[0], int(args[1])
    footer = args[2] if len(args) > 2 else ""
    s = slug()
    refs = api(f"repos/{s}/git/matching-refs/tags/build", paginate=True) or []
    tags = sorted(((int(r["ref"].rsplit("/", 1)[1]), r["object"]["sha"]) for r in refs
                   if re.match(r"^refs/tags/build/\d+$", r["ref"])), reverse=True)
    drafts = draft_builds(api(f"repos/{s}/releases?per_page=100") or [])
    tags = sorted(tags + [(m, d["target_commitish"]) for m, d in drafts.items()], reverse=True)
    prev = None
    for m, tsha in [t for t in tags if t[0] < n][:NOTES_LOOKBACK]:
        cmp = api(f"repos/{s}/compare/{tsha}...{sha}") or {}
        if cmp.get("status") in ("ahead", "identical"):
            prev = (m, cmp)
            break
    out = []
    if prev:
        m, cmp = prev
        lines = []
        for commit in cmp.get("commits", []):
            if len(commit.get("parents", [])) >= 2:
                continue
            first = commit["commit"]["message"].split("\n")[0]
            if first.startswith(("Start ", "Sync shared agent rules")):
                continue
            lines.append(first)
        lines = lines[-NOTES_MAX_LINES:]
        feature = [f"- {line}" for line in lines if not line.startswith("Other: ")]
        other = [f"- {line.removeprefix('Other: ')}" for line in lines if line.startswith("Other: ")]
        if feature:
            out += [f"**What's new since build {m}**", *feature, ""]
        if other:
            out += ["**Other features**", *other, ""]
        if not lines:
            out += [f"Same code as build {m}.", ""]
    out.append(footer)
    print("\n".join(out))
    return 0


# ci-build-place

def ci_build_place(_args):
    """Prints where this CI run keeps the phone build it made: "artifact", or "release" when Olex set
    that for the repo in Pipe (pipe.json's "ci_builds"), when it builds main, whose files the "latest"
    release takes from its pre-release, or when the settings can't be read."""
    import repo_settings
    settings = repo_settings.saved(repo_settings.on_main(slug()))
    release = settings is None or settings.get("ci_builds") == "releases" or os.environ.get("GITHUB_REF_NAME") == "main"
    print("release" if release else "artifact")
    return 0


# ci-mark

def ci_mark(args):
    """Marks this CI run's commit: "built <version>", so that agent-build pc reuses the build, or
    "checked", so that agent-merge takes the full checks as done."""
    marks = {"built": ("ci-build", f"Built in CI: version {''.join(args[1:2])}"),
             "checked": ("full-check", "Passed in CI")}
    if not args or args[0] not in marks or (args[0] == "built" and not "".join(args[1:2])):
        print("Usage: python .agents/py ci-mark built <version> | checked", file=sys.stderr)
        return 2
    context, description = marks[args[0]]
    env = os.environ
    page = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    if api(f"repos/{env['GITHUB_REPOSITORY']}/statuses/{env['GITHUB_SHA']}", method="POST",
           fields={"state": "success", "context": context, "description": description, "target_url": page}) is None:
        print("GitHub didn't take the mark on the commit.", file=sys.stderr)
        return 1
    return 0


def build_releases(s):
    """{n: pre-release} of every build/<n> on GitHub, or None when it didn't answer."""
    found = {}
    page = 1
    while True:
        more = api(f"repos/{s}/releases?per_page=100&page={page}")
        if more is None:
            return None
        if not more:
            return found
        for r in more:
            m = re.match(r"^build/(\d+)$", r["tag_name"])
            if m:
                found[int(m.group(1))] = r
        page += 1


# update-latest

def part_key(name):
    return re.sub(r"[0-9._-]", "", name)


def excluded(name):
    """True if the file matches .agents/hooks/latest-exclude (one glob per line, # for comments)."""
    f = REPO / ".agents" / "hooks" / "latest-exclude"
    if not f.exists():
        return False
    pats = [p.strip() for p in f.read_text().splitlines() if p.strip() and not p.strip().startswith("#")]
    return any(fnmatchcase(name, p) for p in pats)


def update_latest(_args):
    """Keeps the "latest" release ("Development build") holding the newest file of every part from
    main's builds. Its notes list the build of each file. When it can't read main or the builds, it
    changes nothing: an unread new build would put an older one back."""
    s = slug()
    rels = build_releases(s)
    artifacts = artifact_builds(s)
    if rels is None or artifacts is None or sh("git", "fetch", "-q", "--force", "origin", "main", "--tags")[0] != 0:
        print("Couldn't read main or the builds: latest not changed.")
        return 1
    want = {}
    for n, sha in build_tags():
        if not on_main(sha):
            continue
        for a in rels.get(n, {}).get("assets") or artifacts.get(n, {}).get("assets", []):
            if excluded(a["name"]):
                continue
            want.setdefault(part_key(a["name"]), (n, a["name"]))
    if not want:
        print("No build on main has files yet.")
        return 0
    latest = api(f"repos/{s}/releases/tags/latest")
    if not latest:
        sh("gh", "release", "create", "latest", "-R", s, "--target", "main", "--title", "Development build",
           "--latest", "--notes", "Filling in.", check=True)
        latest = api(f"repos/{s}/releases/tags/latest") or {}
    if latest.get("prerelease") or latest.get("name") != "Development build":
        sh("gh", "release", "edit", "latest", "-R", s, "--prerelease=false", "--latest", "--title", "Development build")
    # The tag follows main, so the page's source-code downloads are main's code too (CI only).
    _, main_sha = sh("git", "rev-parse", "origin/main")
    _, cur = sh("git", "ls-remote", "origin", "refs/tags/latest")
    if cur.split("\t")[0].strip() != main_sha.strip():
        if sh("gh", "api", "-X", "PATCH", f"repos/{s}/git/refs/tags/latest", "-f", f"sha={main_sha.strip()}",
              "-F", "force=true", quiet=True)[0] != 0:
            print("Couldn't move the latest tag to main.")
    latest = api(f"repos/{s}/releases/tags/latest") or {}
    body = latest.get("body") or ""
    on_latest = [a["name"] for a in latest.get("assets", [])]
    changed = False
    for old in on_latest:
        if excluded(old):
            sh("gh", "release", "delete-asset", "latest", old, "-R", s, "-y")
            print(f"latest: removed {old} (latest-exclude)")
            changed = True
    with tempfile.TemporaryDirectory() as tmp:
        for key, (n, name) in want.items():
            if name in on_latest and f"- {name}: build {n}" in body.splitlines():
                continue
            if rels.get(n, {}).get("assets"):
                sh("gh", "release", "download", f"build/{n}", "-R", s, "-p", name, "-D", tmp, "--clobber", check=True)
            else:
                sh("gh", "run", "download", artifacts[n]["run"], "-R", s, "-n", name, "-D", tmp, check=True)
            for old in on_latest:
                if old != name and part_key(old) == key:
                    sh("gh", "release", "delete-asset", "latest", old, "-R", s, "-y")
            sh("gh", "release", "upload", "latest", str(Path(tmp) / name), "-R", s, "--clobber", check=True)
            print(f"latest: {name} from build {n}")
            changed = True
    if not changed and not body.startswith("Still in development"):
        changed = True
    if not changed:
        print("latest is up to date.")
        return 0
    lines = [f"- {name}: build {n}" for n, name in want.values()]
    for a in (api(f"repos/{s}/releases/tags/latest") or {}).get("assets", []):
        old = a["name"]
        if excluded(old) or part_key(old) in want:
            continue
        kept = next((line for line in body.splitlines() if line.startswith(f"- {old}: build")), f"- {old}: an older build")
        lines.append(kept)
    notes = ("Still in development, no stable release yet. Each file is the newest build from main; older "
             "builds are on the build/<n> pre-releases or in their CI runs.\n\n" + "\n".join(sorted(lines)))
    sh("gh", "release", "edit", "latest", "-R", s, "--latest", "--notes", notes, check=True)
    return 0


# prune-releases

def prune_releases(args):
    """Deletes old builds: keeps the newest build, the newest on main and the newest of each open
    PR's branch, and deletes the others' build/<n> tags and pre-releases, or their drafts or artifacts. The last KEPT_DRAFTS drafts stay too. Only a build with files
    counts as one of these: a failed build leaves its tag alone, and must not push out the last good
    one. Tags newer than the newest build with files stay too (an upload may still be running, and
    the newest tag holds the build count). Anything it can't read keeps everything."""
    dry = "--dry-run" in args
    s = slug()
    if sh("git", "fetch", "-q", "origin", "main")[0] != 0:
        print("Couldn't fetch main: nothing deleted.")
        return 1
    prs = api(f"repos/{s}/pulls?state=open&per_page=100")
    if prs is None:
        print("Couldn't read the open PRs: nothing deleted.")
        return 1
    heads = []
    for pr in prs:
        if sh("git", "fetch", "-q", "origin", f"refs/pull/{pr['number']}/head")[0] != 0:
            print(f"Couldn't fetch PR #{pr['number']}: nothing deleted.")
            return 1
        heads.append(pr["head"]["sha"])
    rels = build_releases(s)
    if rels is None:
        print("Couldn't read the releases: nothing deleted.")
        return 1
    artifacts = artifact_builds(s)
    if artifacts is None:
        print("Couldn't read the artifacts: nothing deleted.")
        return 1
    published = {n for n, r in rels.items() if r.get("assets")} | set(artifacts)
    drafts = [(n, r["target_commitish"]) for n, r in draft_builds(rels.values()).items()]
    tags = sorted(build_tags() + drafts, reverse=True)
    if not tags:
        return 0
    shas = sorted({sha for _, sha in tags})
    if sh("git", "fetch", "-q", "origin", *shas, quiet=True)[0] != 0:
        if sh("git", "fetch", "-q", "--force", "origin", "--tags")[0] != 0:
            print("Couldn't fetch the builds' commits: nothing deleted.")
            return 1
    newest = max((n for n, _ in tags if n in published), default=0)
    kept = {n for n, _ in tags if n >= newest}
    kept.update(sorted(n for n, _ in drafts if n in published)[-KEPT_DRAFTS:])
    main_done = False
    pr_done = set()
    for n, sha in tags:
        if n not in published:
            continue
        if on_main(sha):
            if not main_done:
                kept.add(n)
                main_done = True
            continue
        for h in heads:
            if h not in pr_done and sh("git", "merge-base", "--is-ancestor", sha, h, quiet=True)[0] == 0:
                kept.add(n)
                pr_done.add(h)
    gone = 0
    for n, _ in tags:
        if n in kept:
            continue
        if dry:
            print(f"Would delete build {n}{' and its release' if n in rels else ' and its artifact' if n in artifacts else ''}.")
        else:
            if n in rels:
                api(f"repos/{s}/releases/{rels[n]['id']}", method="DELETE")
            if n in artifacts:
                api(f"repos/{s}/actions/artifacts/{artifacts[n]['artifact']}", method="DELETE")
            api(f"repos/{s}/git/refs/tags/build/{n}", method="DELETE")
        gone += 1
    print(f"{'Would delete' if dry else 'Deleted'} {gone} old builds.")
    return 0


# upload-build

def upload_build(args):
    """Publishes a PC build's files as a pre-release on its build/<n> tag. agent-build pc runs it in
    the background once the build is installed. Its log is build/logs/upload-build-*.log; in the
    background, a failed upload is also posted on the feature's PR, and it ends the Publish step of
    the build's run record."""
    from base import Finish, die
    from core import Ctx

    c = Ctx("upload-build")
    c.sha, n, version, notes, *files = args
    c.branch = os.environ.get("PIPE_BRANCH", "")
    background = bool(os.environ.get("UPLOAD_BACKGROUND"))
    record = Path(os.environ["PIPE_RUN_FILE"]) if os.environ.get("PIPE_RUN_FILE") else None

    def report(text):
        if background and not text.startswith("result: done"):
            c.report_pr(f"Background upload of build {n}", text)
        if record and record.exists():
            end_publish(record, "done" if text.startswith("result: done") else "failed")

    c.report = report

    def body():
        if not c.gh("release", "create", f"build/{n}", *files, "-R", c.slug, "--verify-tag", "--prerelease",
                    "--title", version, "--notes", notes).ok:
            die(f"Publishing build {n} failed: gh release create didn't finish.")
        # What prune.yml does after a CI build. In a publish, agent-publish does it.
        if not os.environ.get("PIPE_PART_OF_RUN"):
            c.run([sys.executable, "-B", str(c.agents_dir / "py"), "update-latest"])
            c.run([sys.executable, "-B", str(c.agents_dir / "py"), "prune-releases"])
        raise Finish("done", f"Published build {n}: {c.url(f'/releases/tag/build/{n}')}")

    c.main(body)


def end_publish(record, state):
    """Ends the Publish step in a build's run record, once the build itself has ended there."""
    from base import now_iso, write_json
    deadline = time.time() + RECORD_WAIT_SECONDS
    while True:
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if data.get("state") not in ("running", "waiting") or time.time() > deadline:
            break
        time.sleep(1)
    for s in data.get("steps", []):
        if s["name"] == "Publish":
            s["state"] = state
            s["ended"] = now_iso()
    data.pop("background", None)
    if state == "failed":
        data["status"] = data.get("status", []) + ["❌ Publishing the build failed (see the upload log)."]
    write_json(record, data)
