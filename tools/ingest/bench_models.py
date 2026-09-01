"""
Bake-off: can a cheap model do the niche classification as well as Sonnet 5?

We have ground truth — 8,386 companies already classified by the Sonnet 5 swarm,
each with a quoted evidence phrase. So this isn't a vibe check: sample those,
re-classify with a candidate model, and count agreement.

The bar is NOT just agreement. This field is the ABM targeting filter, so a model
that is confidently wrong is worse than one that abstains. Two numbers matter:

  agreement      does it reach the same call?
  over-confidence  does it answer `high` where Sonnet 5 abstained?

Run:  python3 bench_models.py [n_samples]
"""
import json, os, random, sys, time, urllib.request, collections

SCRATCH = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ["OPENROUTER_API_KEY"]
PROMPT = open(f"{SCRATCH}/classify_prompt.md").read()

_env_model = os.environ.get("OPENROUTER_MODEL")
MODELS = [
    m for m in [
        _env_model,
        "qwen/qwen3-30b-a3b-instruct-2507",
        "nvidia/nemotron-3-nano-30b-a3b",
        "google/gemma-3-12b-it",
    ]
    if m
]
# Keep order, drop dupes if OPENROUTER_MODEL matches a listed candidate.
MODELS = list(dict.fromkeys(MODELS))

NICHE_OK = {"Property Management", "Real Estate Brokerage", "Solar", "HVAC",
            "Logistics", "Franchise", "Veterinary", "Funeral Homes",
            "Self-storage", "Dental", "Medical Staffing", "Other"}


def call(model: str, chunk: list[dict]) -> tuple[list[dict], dict]:
    """One request, same instructions the swarm agents were given."""
    lines = "\n".join(json.dumps(c, ensure_ascii=False) for c in chunk)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT.replace("{RESULT_PATH}", "your reply")},
            {"role": "user", "content":
                f"Classify these {len(chunk)} companies.\n\n{lines}\n\n"
                f"Reply with ONLY the JSONL — one line per company, {len(chunk)} lines, "
                f"row numbers 0-{len(chunk)-1}. No prose, no code fences."},
        ],
        "temperature": 0,
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions", method="POST",
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        data=json.dumps(body).encode())
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.load(r)
    text = data["choices"][0]["message"]["content"]
    usage = data.get("usage") or {}
    usage["seconds"] = time.time() - t0

    out = []
    for line in text.splitlines():
        line = line.strip().strip("`").strip(",")
        if not line.startswith("{"):
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out, usage


def load_truth(n: int) -> list[dict]:
    """Sample companies the swarm already answered, with their descriptions."""
    pairs = []
    for fn in sorted(os.listdir(f"{SCRATCH}/chunks")):
        if not fn.endswith(".jsonl"):
            continue
        cid = fn[:-6]
        rp = f"{SCRATCH}/results/{cid}.jsonl"
        if not os.path.exists(rp):
            continue
        src = [json.loads(l) for l in open(f"{SCRATCH}/chunks/{fn}") if l.strip()]
        for line in open(rp):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                got = json.loads(line)
            except Exception:
                continue
            i = got.get("n")
            if isinstance(i, int) and 0 <= i < len(src):
                pairs.append({"src": src[i], "truth": got})
    random.seed(7)
    # Stratify so the sample isn't all easy Others.
    by = collections.defaultdict(list)
    for p in pairs:
        by[",".join(p["truth"].get("niche") or []) or "blank"].append(p)
    out, per = [], max(1, n // max(len(by), 1))
    for k in sorted(by, key=lambda k: -len(by[k])):
        out += random.sample(by[k], min(per, len(by[k])))
    random.shuffle(out)
    return out[:n]


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    sample = load_truth(n)
    print(f"ground truth sample: {len(sample)} companies "
          f"(already classified by the Sonnet 5 swarm)\n")

    chunk = [{"n": i, "name": p["src"].get("name"), "domain": p["src"].get("domain"),
              "current": p["src"].get("current"), "desc": p["src"].get("desc")}
             for i, p in enumerate(sample)]

    print(f"{'model':<28} {'agree':>7} {'over-conf':>10} {'rows':>6} {'sec':>6} {'$/8386':>9}")
    print("-" * 72)
    results = {}
    for model in MODELS:
        try:
            got, usage = call(model, chunk)
        except Exception as e:
            print(f"{model:<28}   ERROR {str(e)[:34]}")
            continue
        by_n = {g.get("n"): g for g in got if isinstance(g.get("n"), int)}
        agree = overconf = scored = 0
        misses = []
        for i, p in enumerate(sample):
            g = by_n.get(i)
            if not g:
                continue
            if p["truth"].get("c") != "high":
                # No reliable truth for this row — only use it for the
                # over-confidence check below.
                if g.get("c") == "high":
                    overconf += 1
                continue
            scored += 1
            t_niche = set(p["truth"].get("niche") or [])
            g_niche = {v for v in (g.get("niche") or []) if v in NICHE_OK}
            if t_niche == g_niche:
                agree += 1
            elif len(misses) < 3:
                misses.append((p["src"].get("name"), sorted(t_niche), sorted(g_niche)))

        pin = usage.get("prompt_tokens", 0); pout = usage.get("completion_tokens", 0)
        per_row = (pin + pout) / max(scored, 1)
        est = per_row * 8386 / 1e6 * 0.08   # rough blended $/M across these tiers
        results[model] = (agree / max(scored, 1), overconf, scored, misses)
        print(f"{model:<28} {agree/max(scored,1):6.0%} {overconf:10d} "
              f"{scored:6d} {usage['seconds']:6.0f} {est:9.2f}")

    print("\ndisagreements (truth -> candidate):")
    for model, (_, _, _, misses) in results.items():
        if misses:
            print(f"\n  {model}")
            for name, t, g in misses:
                print(f"    {str(name)[:30]:<30} {','.join(t) or '-'}  ->  {','.join(g) or '-'}")


if __name__ == "__main__":
    main()
