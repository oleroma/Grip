"""The words a build is started with, the same on the PC and in CI, and the one check of them.

    --steps stls,3mfs,zips    the steps to do, without gaps: stls, 3mfs, zips, release
    --from 37                 the CI build that gives what this one doesn't make (only in CI)
    --version patch           of the zips: current, patch, minor, major or a number such as 0.2.0 (only in CI)
    anything else             a name: it picks what the first step makes (tools/release/README.md)

    python tools/release/build_words.py    the workflow runs this: checks the words in ARGS, and gives its other jobs
                                           first, last, names, from and version

What Pipe offers of these is in .agents/build-form.json.
"""
import os
import re
import sys
from dataclasses import dataclass

STEPS = ("stls", "3mfs", "zips")
CI_STEPS = (*STEPS, "release")   # release_zips.py publishes; a PC build never does
CI_DEFAULT = ("stls", "3mfs")
MAIN = "refs/heads/main"
CURRENT = "current"
VERSION = re.compile(r"current|patch|minor|major|\d+\.\d+\.\d+")


@dataclass(frozen=True)
class Words:
    steps: tuple      # in the order they run; empty: not asked for
    source: str       # the build of --from, or ""
    version: str      # or ""
    names: tuple


def parse(words):
    """The Words in a list of them. Stops at one that means nothing."""
    given, names, rest = {}, [], list(words)
    while rest:
        word = rest.pop(0)
        if not word.startswith("--"):
            names.append(word)
            continue
        if word not in ("--steps", "--from", "--version"):
            raise SystemExit("There is no %s: a build takes --steps, --from, --version and names." % word)
        if word in given:
            raise SystemExit("%s is there twice." % word)
        if not rest or rest[0].startswith("--"):
            raise SystemExit("%s needs a value after it." % word)
        given[word] = rest.pop(0)
    asked = [step for step in given.get("--steps", "").lower().split(",") if step]
    wrong = [step for step in asked if step not in CI_STEPS]
    if wrong or "--steps" in given and not asked:
        raise SystemExit("There is no step %s: the steps are %s." % (", ".join(wrong) or given["--steps"], ", ".join(CI_STEPS)))
    source, version = given.get("--from", ""), given.get("--version", "")
    if source and not re.fullmatch("[0-9]+", source):
        raise SystemExit("--from takes the number of a CI build, not %s." % source)
    if version and not VERSION.fullmatch(version):
        raise SystemExit("--version takes current, patch, minor, major or a number such as 0.2.0, not %s." % version)
    return Words(tuple(step for step in CI_STEPS if step in asked), source, version, tuple(names))


def problem(words, ref):
    """Why these Words can't run together, in one sentence, or None. They have steps; ref: what CI builds, None on the PC."""
    steps, first, last = words.steps, words.steps[0], words.steps[-1]
    whole = CI_STEPS[CI_STEPS.index(first):CI_STEPS.index(last) + 1]
    if steps != whole:
        return "The steps can't have a gap: take %s." % ",".join(whole)
    if ref is None and last == "release":
        return "A release is made in CI, not on the PC."
    if ref is None and words.source:
        return "--from works only in CI: a build on the PC goes on from the files that are there."
    if ref is None and words.version:
        return "--version works only in CI: zips made on the PC are only for testing."
    if words.version and "zips" not in steps:
        return "--version is only for a build with the zips step."
    if words.source and first == "stls" and not words.names:
        return "Every STL is made new, so nothing comes from build %s: leave out --from, or name some STLs." % words.source
    if last != "release":
        return None
    if ref != MAIN:
        return "A release is made only from main."
    if words.names:
        return "A release can't be made of only some names: stop after the zips, look at what changes, then release that build."
    if first == "release" and not words.source:
        return "The release step needs --from, with the number of the build whose zips it publishes."
    return None


def read(words, default, ref=None):
    """parse and problem in one. default: the steps when none are asked for."""
    parsed = parse(words)
    if not parsed.steps:
        parsed = Words(default, parsed.source, parsed.version, parsed.names)
    wrong = problem(parsed, ref)
    if wrong:
        raise SystemExit(wrong)
    return parsed


def main():
    try:
        words = read(os.environ.get("ARGS", "").split(), CI_DEFAULT, os.environ["GITHUB_REF"])
    except SystemExit as e:
        raise SystemExit("::error title=Build::%s" % e)
    lines = ["first=" + words.steps[0], "last=" + words.steps[-1], "names=" + " ".join(words.names),
             "from=" + words.source, "version=" + (words.version or CURRENT)]
    print(*lines, sep="\n")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
