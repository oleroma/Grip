"""What a run asks GitHub, and what it writes there: PRs, builds, checks and CI runs."""

import json
import re
import time
from datetime import datetime, timezone

import releases
from base import die


def own_pr(pr, slug):
    """True for a PR from the repo's own branch, not from a fork (whose repo can be deleted: null)."""
    return ((pr["head"].get("repo") or {}).get("full_name") or "").lower() == slug.lower()


class GitHub:
    """The part of a run (core.Ctx) that talks to GitHub."""

    def own_prs(self):
        """The open PRs into main from this repo's own branches, or None when GitHub didn't answer. In a
        public repo anyone can open one from a fork, with any branch name: those aren't Olex's."""
        prs = self.api(f"repos/{self.slug}/pulls?base=main&state=open&per_page=100")
        return [p for p in prs if own_pr(p, self.slug)] if isinstance(prs, list) else None

    def pr_number(self, branch):
        prs = self.api(f"repos/{self.slug}/pulls?head={self.owner}:{branch}&base=main&state=open")
        return str(prs[0]["number"]) if prs else ""

    def pr_ready(self, n):
        pr = self.api(f"repos/{self.slug}/pulls/{n}")
        if not pr or not pr.get("draft"):
            return
        if self.api(f"repos/{self.slug}/pulls/{n}/ccr/ready_for_review", method="POST") is None:
            self.gh("pr", "ready", n, "-R", self.slug)

    def build_tags(self):
        """[(n, sha)] of every build/<n> tag on GitHub, newest first. A repo whose PC builds stay on the PC
        has no tags: its CI builds are drafts."""
        if self.local_builds():
            return sorted(((n, d["target_commitish"]) for n, d in self.drafts().items()), reverse=True)
        return releases.parse_tags(self.git("ls-remote", "--tags", "origin", "refs/tags/build/*", check=False))

    def known_tags(self):
        """build_tags, asked once per run: for questions about builds that were there when it started."""
        if self._tags is None:
            self._tags = self.build_tags()
        return self._tags

    def newest_build_tag(self, sha):
        for n, s in self.build_tags():
            if s == sha:
                return str(n)
        return ""

    def drafts(self):
        """{n: release} of the draft releases named build/<n>. GitHub shows drafts only to who can push."""
        rels = self.api(f"repos/{self.slug}/releases?per_page=100")
        return releases.draft_builds(rels if isinstance(rels, list) else [])

    def release(self, n):
        if self.local_builds():
            return self.drafts().get(int(n))
        rel = self.api(f"repos/{self.slug}/releases/tags/build/{n}")
        return rel or (releases.artifact_builds(self.slug) or {}).get(int(n))

    def download_build(self, n, folder):
        """Downloads the files of build <n>, from its release or its artifact. True when it worked."""
        rel = self.release(n) or {}
        if rel.get("artifact"):
            return self.gh("run", "download", rel["run"], "-R", self.slug, "-n", rel["assets"][0]["name"], "-D", str(folder)).ok
        return self.gh("release", "download", f"build/{n}", "-R", self.slug, "-D", str(folder)).ok

    def published_build(self, sha):
        """True if a build of <sha> was published: a build/<n> tag on it whose pre-release or artifact has files."""
        return any(s == sha and self.has_files(n) for n, s in self.known_tags())

    def has_files(self, n):
        return bool((self.release(n) or {}).get("assets"))

    def published_builds(self):
        """{n: file names} of the newest builds that have files, or None when GitHub didn't answer. A build
        that failed isn't one: it leaves only its tag, since the number is claimed before the build."""
        rels = self.api(f"repos/{self.slug}/releases?per_page=100")
        artifacts = releases.artifact_builds(self.slug)
        if not isinstance(rels, list) or artifacts is None:
            return None
        found = {int(r["tag_name"].removeprefix("build/")): r for r in rels
                 if re.match(r"^build/\d+$", r["tag_name"]) and r.get("assets")}
        return {n: [a["name"] for a in r["assets"]] for n, r in {**artifacts, **found}.items()}

    def main_build(self):
        """The commit of the newest published build of main itself (agent-publish), or ""."""
        first = set(self.git("rev-list", "--first-parent", "-n", "200", "origin/main", check=False).split())
        seen = set()
        for _, sha in self.known_tags():
            if sha in seen:
                continue
            seen.add(sha)
            if sha in first and self.published_build(sha):
                return sha
        return ""

    def build_url(self, n, rel):
        """The page of build <n>. A draft has no tag, so GitHub gives its page another address; an
        artifact's page is its CI run."""
        return rel["html_url"] if rel.get("draft") or rel.get("artifact") else self.url(f"/releases/tag/build/{n}")

    def release_lines(self, n):
        rel = self.release(n) or {}
        lines = [f"Published build {rel.get('name', n)}: {self.build_url(n, rel)}"]
        for a in rel.get("assets", []):
            lines.append(f"{a['name']}: direct download link {a['browser_download_url']}")
        return lines

    def checked(self, sha):
        st = self.api(f"repos/{self.slug}/commits/{sha}/status") or {}
        return any(s.get("context") == "full-check" and s.get("state") == "success" for s in st.get("statuses", []))

    def mark_checked(self, sha, description):
        return self.api(f"repos/{self.slug}/statuses/{sha}", method="POST",
                        fields={"state": "success", "context": "full-check", "description": description}) is not None

    def report_pr(self, what, text):
        """Posts a PC run's result on the branch's open PR, also when the branch got new commits
        meanwhile, so the thread agent watching that PR wakes up even when the Remote Control report
        never reaches it. Without a known branch, it's the PR whose head is this commit."""
        sha = self.sha or self.git("rev-parse", "HEAD", check=False)
        prs = self.own_prs() or []
        pr = next((p["number"] for p in prs if self.branch and p["head"]["ref"] == self.branch), None)
        if pr is None:
            pr = next((p["number"] for p in prs if p["head"]["sha"] == sha), None)
        if pr is None and self.branch:
            # The checks after a merge: its PR is closed.
            closed = self.api(f"repos/{self.slug}/pulls?head={self.owner}:{self.branch}&base=main&state=closed")
            pr = next((p["number"] for p in closed or [] if p.get("merged_at")), None)
        if pr is None:
            return
        body = f"{what} of {sha[:7]} finished:\n\n```\n{text}\n```\n\n_Posted by {self.script} pc._"
        self.api(f"repos/{self.slug}/issues/{pr}/comments", method="POST", fields={"body": body})

    # CI builds

    def wait_main_cache(self):
        for i in range(60):
            r = self.gh("run", "list", "-R", self.slug, "--workflow", "cache.yml", "--branch", "main",
                        "--limit", "5", "--json", "status")
            try:
                running = [x for x in json.loads(r.out or "[]") if x.get("status") != "completed"]
            except json.JSONDecodeError:
                running = []
            if not running:
                return
            if i == 0:
                self.status("⏳ Waiting for main's cache run to finish first (up to 30 min).")
            time.sleep(30)

    def find_run(self, workflow, branch, match, event=None):
        for _ in range(30):
            time.sleep(4)
            args = ["run", "list", "-R", self.slug, "--workflow", workflow, "--branch", branch, "--limit", "10",
                    "--json", "databaseId,headSha,createdAt"]
            if event:
                args += ["--event", event]
            try:
                runs = json.loads(self.gh(*args).out or "[]")
            except json.JSONDecodeError:
                runs = []
            for r in runs:
                if match(r):
                    return str(r["databaseId"])
        return ""

    def wait_run(self, run_id, on_poll=None, every=15):
        """Waits for a workflow run to end; returns True if it passed."""
        url = self.url(f"/actions/runs/{run_id}")
        while True:
            time.sleep(every)
            if on_poll:
                on_poll()
            st = self.api_retry(f"repos/{self.slug}/actions/runs/{run_id}")
            if st is None:
                die(f"Lost contact with GitHub while the run was going: {url} (the run goes on).")
            if st.get("status") == "completed":
                return st.get("conclusion") == "success"

    def run_fallback(self, checks=False, words=()):
        """Runs fallback.yml on self.branch, with the words for the repo's own build, and waits for it. Returns (passed, run id, url)."""
        sha = self.git("rev-parse", self.head)
        self.wait_main_cache()
        since = datetime.fromtimestamp(time.time() - 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.gh("workflow", "run", "fallback.yml", "-R", self.slug, "--ref", self.branch, "-f",
                f"checks={'true' if checks else 'false'}", *(["-f", "args=" + " ".join(words)] if words else []), check=True)
        run_id = self.find_run("fallback.yml", self.branch,
                               lambda r: r["headSha"] == sha and r["createdAt"] >= since, event="workflow_dispatch")
        if not run_id:
            die("Started the fallback workflow but couldn't find its run.")
        url = self.url(f"/actions/runs/{run_id}")
        if checks:
            self.status(f"🔎 Running the full checks in CI: [CI run]({url})")
        else:
            self.status(f"🔨☁️{self.what_emoji()} Building in CI: [CI run]({url})")
        published = [False]

        def poll():
            if published[0] or not self.fallback_published(run_id):
                return
            n = self.newest_build_tag(sha)
            if n and self.has_files(n):
                published[0] = True
                self.status(f"📦 Build {n} published: [build {n}]({self.build_url(n, self.release(n) or {})})")
                for line in self.release_lines(n):
                    self.out(line)

        return self.wait_run(run_id, None if checks else poll), run_id, url

    def run_jobs(self, run_id):
        return (self.api(f"repos/{self.slug}/actions/runs/{run_id}/jobs") or {}).get("jobs", [])

    def fallback_published(self, run_id):
        """True once every job's "Publish" steps have ended well. A job may have two, a release for when
        GitHub refused the artifact, so a skipped one doesn't count."""
        jobs = [j for j in self.run_jobs(run_id) if j.get("conclusion") != "skipped"]
        publish = []
        for j in jobs:
            steps = j.get("steps") or []
            if not steps and j.get("status") != "completed":
                return False
            publish += [s for s in steps if s["name"].startswith("Publish") and s.get("conclusion") != "skipped"]
        return bool(publish) and all(p.get("conclusion") == "success" for p in publish)

    def failed_steps(self, run_id):
        out = []
        for j in self.run_jobs(run_id):
            if j.get("conclusion") == "failure":
                steps = [s["name"] for s in j.get("steps") or [] if s.get("conclusion") == "failure"]
                out.append(f"{j['name']}: {', '.join(steps)}")
        return "; ".join(out) or "(see the run)"

    def ci_tail(self, run_id):
        self.tail = []
        for j in self.run_jobs(run_id):
            if j.get("conclusion") != "failure":
                continue
            r = self.gh("api", f"repos/{self.slug}/actions/jobs/{j['id']}/logs")
            lines = []
            for line in r.out.splitlines():
                line = re.sub(r"^\ufeff", "", line)
                line = re.sub(r"^[0-9T:.-]+Z ", "", line)
                if line.startswith("##[error]"):
                    lines.append(line)
                    break
                if not re.match(r"^##\[(group|endgroup)\]", line):
                    lines.append(line)
            self.tail += [f"Last lines of failed job {j['id']}:"] + [f"  {l}" for l in lines[-31:]]
