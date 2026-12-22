"""info: what Pipe shows before it starts a run, as one JSON object on stdout: the repo's open PRs
into main and its newest builds. Reads GitHub only."""

import json
import re

import releases

NEWEST_BUILDS = 12


def main(_args):
    s = releases.slug()
    prs = releases.api(f"repos/{s}/pulls?base=main&state=open&per_page=100")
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
                                  "published": r.get("published_at", ""),
                                  "files": [a["name"] for a in r["assets"]]})
    out["builds"] = sorted(out["builds"], key=lambda b: -b["n"])[:NEWEST_BUILDS]
    print(json.dumps(out))
    return 0
