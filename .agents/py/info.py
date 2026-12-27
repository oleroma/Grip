"""info: what Pipe shows before it starts a run, as one JSON object on stdout: the repo's open PRs
into main and its newest builds. Reads GitHub only."""

import base64
import json
import re
from concurrent.futures import ThreadPoolExecutor

import releases
from build import STEPS_FILE, parse_steps
from github import own_pr

NEWEST_BUILDS = 12


def build_steps(slug, sha):
    """The steps the build at <sha> can run one by one: [{"id", "name"}]."""
    file = releases.api(f"repos/{slug}/contents/{STEPS_FILE}?ref={sha}")
    if not isinstance(file, dict) or "content" not in file:
        return []
    text = base64.b64decode(file["content"]).decode("utf-8", errors="replace")
    return [{"id": i, "name": name} for i, name in parse_steps(text)]


def main(_args):
    s = releases.slug()
    prs = releases.api(f"repos/{s}/pulls?base=main&state=open&per_page=100")
    if prs is not None:
        prs = [p for p in prs if own_pr(p, s)]  # A fork's branch isn't here to build or merge.
    rels = releases.api(f"repos/{s}/releases?per_page=30")
    with ThreadPoolExecutor(8) as pool:
        steps = list(pool.map(lambda p: build_steps(s, p["head"]["sha"]), prs or []))
    out = {
        "slug": s,
        "build": (releases.REPO / ".agents" / "hooks" / "build").exists(),
        "error": "" if prs is not None and rels is not None else "Couldn't read GitHub (is gh signed in?).",
        "prs": [{"number": p["number"], "title": p["title"], "branch": p["head"]["ref"], "draft": p["draft"],
                 "sha": p["head"]["sha"][:7],
                 "steps": st} for p, st in zip(prs or [], steps)],
        "builds": [],
    }
    for r in rels or []:
        m = re.match(r"^build/(\d+)$", r.get("tag_name", ""))
        if m and r.get("assets"):
            out["builds"].append({"n": int(m.group(1)), "version": r.get("name", ""),
                                  "published": r.get("published_at") or r.get("created_at", ""),
                                  "files": [a["name"] for a in r["assets"]]})
    have = {b["n"] for b in out["builds"]}
    for n, a in (releases.artifact_builds(s) or {}).items():
        if n not in have:
            out["builds"].append({"n": n, "version": a["name"], "published": a["created_at"],
                                  "files": [f["name"] for f in a["assets"]]})
    out["builds"] = sorted(out["builds"], key=lambda b: -b["n"])[:NEWEST_BUILDS]
    print(json.dumps(out))
    return 0
