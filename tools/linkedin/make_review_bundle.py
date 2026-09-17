"""Build the single-file review bundle for an AI reviewer of the LinkedIn engine plan.

Usage: python3 -m tools.linkedin.make_review_bundle --version v2 [--out PATH]
Writes context/process/review/linkedin-engine-review-bundle-<date>-<version>.md with the review
request, a manifest (lines, last commit, sha256 prefix) and every source document inlined in full.
Stdlib only. No network.
"""
import argparse, datetime as dt, hashlib, json, re, subprocess, sys, os

FILES = [
 ("context/process/14-linkedin-engine-review-pack.md", "Reviewer brief, critique questions, open items"),
 ("context/process/12-linkedin-engine-prd.md", "The PRD under review (authoritative)"),
 ("context/process/review/linkedin-engine-review-findings-2026-09-17.json", "First external review: 15 findings (all applied, PRD §12)"),
 ("context/process/review/linkedin-engine-second-pass-2026-09-17.md", "Second pass: consistency, simplification, gaps (PRD §13)"),
 ("context/process/13-linkedin-engine-setup.md", "Accounts and setup steps"),
 ("context/process/11-linkedin-heyreach.md", "Integration contract with the planner, routing, hooks, dispatch, events, KPI"),
 ("context/research/linkedin-engine/01-seat-session-and-checkpoints.md", "Research note 01"),
 ("context/research/linkedin-engine/02-governor-and-pacing.md", "Research note 02 (governor policy, authoritative on numbers)"),
 ("context/research/linkedin-engine/03-sequence-engine-and-state.md", "Research note 03"),
 ("context/research/linkedin-engine/04-runtime-and-storage.md", "Research note 04 (Lambda recommendation superseded by Convex; mechanisms mapped in PRD §3)"),
 ("context/research/linkedin-engine/05-accept-and-reply-detection.md", "Research note 05"),
 ("context/research/linkedin-engine/06-messaging-and-copy.md", "Research note 06"),
 ("context/research/linkedin-engine/07-safety-ops-crm-and-rollout.md", "Research note 07"),
 ("context/research/linkedin-engine/08-convex-runtime.md", "Research note 08 (Convex facts and patterns)"),
 ("context/research/unipile-reliability-2026-09-17.md", "Vendor report: Unipile"),
 ("context/research/unipile-prior-art-2026-09-17.md", "Prior art and sourced limits"),
 ("context/research/linkedin-outreach-alternatives-2026-09-17.md", "Vendor landscape (20 vendors)"),
 ("context/research/swarmhit-reliability-2026-09-17.md", "Vendor report: Swarmhit"),
 ("context/research/aimfox-reliability-2026-09-17.md", "Vendor report: Aimfox"),
 ("tools/linkedin/CLAUDE.md", "Tool directory rules and layout"),
 ("tools/CLAUDE.md", "The ledger law every tool obeys"),
 ("context/process/09-agent-operator.md", "How the operator (a Claude Code swarm) runs a day"),
 ("tools/linkedin/convex/_generated/ai/guidelines.md", "Convex rules the implementers follow"),
]

REQUEST = """# LinkedIn engine review bundle (input for an AI reviewer), {date}, {version}

## 0 · Review request

You are reviewing the implementation plan for Nairon AI's own LinkedIn outreach engine: a headless sequencer on Unipile primitives with a Convex runtime, integrated into an existing Python outbound pipeline (planner, routing, hooks, dispatch, events, ledger). Internal use only, two LinkedIn seats now, five later. Nothing is built beyond a scaffold; the build is paused for this review.

This is pass {passno}. The previous external findings (document 3) are applied and mapped in PRD §12; a second internal pass (document 4) is mapped in PRD §13. Do not re-raise a finding that §12 or §13 already resolves unless the resolution itself is wrong; say so explicitly when you think it is.

Your job: critique the plan, not restate it. Every finding must cite a PRD section (document 2, e.g. §2.3) or a research note, state the claim under review, the evidence or reasoning that contradicts or weakens it, and a concrete proposed change. Priorities: LinkedIn account safety, correctness of the reserve → beginSend → send → record path under Convex's at-most-once actions, poll-first detection and freshness, the Python/Convex trust boundary and its ten routes, the rollout gates and canary measurement, simplicity for a two-seat canary, and estimate realism.

Output format (strict): a JSON array of findings, each object with keys `id` (F1..), `severity` (`blocker` | `major` | `minor` | `question`), `section`, `claim`, `problem`, `evidence`, `proposed_change`, `affects` (WPU ids or "none"). After the array, a short plain-text summary: the three findings that change the plan most, and whether wave 1 (governor, schema, transport) may start.

Constraints: do not invent numbers; where sources disagree, say which you trust and why; the decisions log excerpt (document {decdoc}) is settled unless you can show a safety consequence; the ledger law (document {ledgerdoc}) and the Convex guidelines (document {convexdoc}) are constraints, not options.

## 1 · Manifest

| # | Path | What it is | Lines | Last commit | sha256[:12] |
|---|---|---|---|---|---|
"""

def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:12]

def lastcommit(p):
    r = subprocess.run(["git", "log", "-1", "--format=%h %ad", "--date=short", "--", p], capture_output=True, text=True)
    return r.stdout.strip() or "uncommitted"

def decisions_excerpt():
    dec = open("context/process/decisions.md").read()
    parts = re.split(r"(?m)^### ", dec)
    keep = [p for p in parts if re.match(r"2026-09-1[67]", p) and re.search(r"LinkedIn|HeyReach|Unipile|engine|Swarmhit|Aimfox|vendor|grill|Convex|review", p)]
    return "### " + "\n### ".join(keep) if keep else "(none)"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v2")
    ap.add_argument("--pass-number", type=int, default=2)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    date = dt.date.today().isoformat()
    files = [(p, w) for p, w in FILES if os.path.exists(p)]
    specs = json.load(open("context/process/wp-specs.json"))["specs"]
    wpu = {k: specs[k] for k in specs if k.startswith("WPU")}
    n = len(files)
    out = [REQUEST.format(date=date, version=a.version, passno=a.pass_number, decdoc=n + 1,
                          ledgerdoc=[i for i, (p, _) in enumerate(files, 1) if p == "tools/CLAUDE.md"][0],
                          convexdoc=[i for i, (p, _) in enumerate(files, 1) if p.endswith("guidelines.md")][0])]
    for i, (p, what) in enumerate(files, 1):
        lines = sum(1 for _ in open(p, errors="ignore"))
        out.append(f"| {i} | `{p}` | {what} | {lines} | {lastcommit(p)} | {sha(p)} |")
    dex = decisions_excerpt()
    out.append(f"| {n+1} | `context/process/decisions.md` (excerpt: 2026-09-16/17 LinkedIn entries) | Settled decisions; override older text | {dex.count(chr(10))} | {lastcommit('context/process/decisions.md')} | (excerpt) |")
    out.append(f"| {n+2} | `context/process/wp-specs.json` keys WPU* | The work packages the swarm executes | (json) | {lastcommit('context/process/wp-specs.json')} | (subset) |")
    out.append("\n## 2 · Documents, in full\n")
    for i, (p, what) in enumerate(files, 1):
        out.append(f"\n\n===== DOCUMENT {i} · {p} =====\n\n")
        out.append(open(p, errors="ignore").read())
    out.append(f"\n\n===== DOCUMENT {n+1} · context/process/decisions.md (excerpt) =====\n\n" + dex)
    out.append(f"\n\n===== DOCUMENT {n+2} · context/process/wp-specs.json WPU* =====\n\n```json\n" + json.dumps(wpu, indent=1, ensure_ascii=False) + "\n```\n")
    path = a.out or f"context/process/review/linkedin-engine-review-bundle-{date}-{a.version}.md"
    open(path, "w").write("\n".join(out))
    print(path, os.path.getsize(path) // 1024, "KB;", sum(1 for _ in open(path)), "lines;", n + 2, "documents")

if __name__ == "__main__":
    main()
