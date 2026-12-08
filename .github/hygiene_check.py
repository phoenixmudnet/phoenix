#!/usr/bin/env python3
"""Checks new commits, pull request text and added lines for tooling references."""
import hashlib
import os
import re
import subprocess
import sys

ANYONE = {"c70eca6b0f88f44d", "7d3194f79e645c42", "60965168ce762e94", "be3b5ed12e072cc3", "a625159d18da5718"}
OWNER_TERMS = {"c857d09db23e6822", "3ea125d0bff386e6", "5d72436256ada538", "57de4cf40144bdf7", "487b91042c7cf27a",
               "32e83e92d45d71f6", "053ea4804ef1bb33", "2e8aae79d9566c63", "4c9a050c99eebfb3"}
OWNER_IDS = {"fb5e08eb1ffda831", "f7c69d777350e1c2", "d0eae803c84135da"}
SESSION = re.compile(r"session_[0-9A-Za-z]{8,}")
NARRATIVE = re.compile(r"\b(I've|I'm|I'll|Let's)\b|^(This commit|This change)\b", re.M)
ZERO = "0" * 40


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, errors="replace").stdout


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def found(text, table):
    words = re.findall(r"[a-z0-9]+", text.lower())
    grams = words + [a + " " + b for a, b in zip(words, words[1:])]
    return any(digest(g) in table for g in grams)


def check_text(text, owner, where):
    out = []
    if found(text, ANYONE | OWNER_TERMS if owner else ANYONE):
        out.append(f"{where}: refused term")
    if SESSION.search(text):
        out.append(f"{where}: session id")
    if owner and NARRATIVE.search(text):
        out.append(f"{where}: narrative phrasing")
    if owner and any(ord(ch) > 127 for ch in text):
        out.append(f"{where}: non-ASCII text")
    return out


def span():
    if os.environ.get("EVENT") == "pull_request":
        head = os.environ["HEAD"]
        base = git("merge-base", os.environ["BASE"], head).strip()
        return base, head
    after = os.environ.get("AFTER") or "HEAD"
    before = os.environ.get("BEFORE") or ZERO
    if before != ZERO:
        try:
            git("cat-file", "-e", before + "^{commit}")
            return before, after
        except subprocess.CalledProcessError:
            pass
    default = "origin/" + (os.environ.get("DEFAULT_BRANCH") or "main")
    return git("merge-base", default, after).strip(), after


def check_commits(base, head):
    out = []
    for c in git("rev-list", f"{base}..{head}").split():
        email, who, committer, message = git("log", "-1", "--format=%ae%x00%an %ae%x00%cn %ce%x00%B", c).split("\0", 3)
        owner = digest(email.strip().lower()) in OWNER_IDS
        out += check_text(f"{who}\n{committer}", False, f"{c[:9]} author")
        out += check_text(message, owner, f"{c[:9]} message")
    return out


def check_added(base, head):
    out = []
    path, line = "", 0
    for row in git("diff", "--no-color", "--unified=0", base, head).splitlines():
        if row.startswith("+++ "):
            path = row[6:] if row.startswith("+++ b/") else row[4:]
            if path != "/dev/null" and found(path, ANYONE | OWNER_TERMS):
                out.append(f"{path}: refused name")
        elif row.startswith("@@"):
            line = int(re.search(r"\+(\d+)", row).group(1))
        elif row.startswith("+"):
            out += check_text(row[1:], False, f"{path}:{line}")
            line += 1
    return out


def main():
    base, head = span()
    report = check_commits(base, head) + check_added(base, head)
    if os.environ.get("EVENT") == "pull_request":
        owner = os.environ.get("PR_AUTHOR") == os.environ.get("OWNER_LOGIN")
        text = (os.environ.get("PR_TITLE") or "") + "\n" + (os.environ.get("PR_BODY") or "")
        report += check_text(text, owner, "pull request text")
    for problem in report:
        print(f"::error::{problem}")
    print(f"{len(report)} problems in {base[:9]}..{head[:9]}")
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
