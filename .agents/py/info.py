"""info: what Pipe shows before it starts a run, as one JSON object on stdout: the repo's open PRs
into main and its newest builds. Reads GitHub only."""

import json
import re

import releases
from github import own_pr

NEWEST_BUILDS = 12


def main(_args):
    s = releases.slug()
    prs = releases.api(f"repos/{s}/pulls?base=main&state=open&per_page=100")
    if prs is not None:
        prs = [p for p in prs if own_pr(p, s)]  # A fork's branch isn't here to build or merge.
    rels = releases.api(f"repos/{s}/releases?per_page=30")
    out = {
        "slug": s,
        "build": (releases.REPO / ".agents" / "hooks" / "build").exists(),
        "error": "" if prs is not None and rels is not None else "Couldn't read GitHub (is gh signed in?).",
        "prs": [{"number": p["number"], "title": p["title"], "branch": p["head"]["ref"], "draft": p["draft"],
                 "sha": p["head"]["sha"][:7]} for p in prs or []],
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
