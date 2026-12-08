"""Retrieval experiment: can the retrieval layer find the right template or tool for a question?

Question set: the 60 regression + development questions (benchmark/v2/splits.json). The heldout split is never read.
Gold: the worked plans in scripts/smoke_templates.py and scripts/smoke_v2_development.py
      (46 answer questions with a gold tool; 14 clarify / abstain questions that should be asked back).

Corpora (what is searched)
  cards       one card per tool: name, description, parameter names and allowed values (26 tools)
  cards+ex    cards plus the other benchmark questions as worked examples, leave-one-out:
                loo-id     the question itself is removed
                loo-shape  every example with the same plan shape (tool + argument names) is removed as well,
                           so near-identical variants (V2Q049 / 050 / 051) cannot help each other
Retrievers, one change at a time
  bm25        BM25 (rank_bm25, Okapi) on lower-case word tokens
  faiss       dense: BAAI/bge-small-en-v1.5 embeddings in a FAISS inner-product index (cosine)
  hybrid      reciprocal rank fusion (k = 60) of bm25 and faiss
  hybrid+rr   hybrid top 20 documents re-scored by the cross-encoder BAAI/bge-reranker-base
Metrics (tool level; a tool's score is its best document)
  recall@1, recall@3, MRR on the 46 answer questions; mean latency per query (ms, retrieval only)
  ask-AUROC: how well a LOW top score separates the 14 should-ask questions from the 46 answer questions
             (0.5 = no signal); reported without choosing a threshold, so nothing is tuned on these questions

    python fa26/scripts/retrieval_eval.py            # writes fa26/reports/retrieval_eval/<date>/
"""
from __future__ import annotations

import ast
import csv
import json
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path

FA26 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FA26 / "src"))
from tools.adapter import RETRIEVAL_TOOLS  # noqa: E402
from tools.templates import TOOLS  # noqa: E402

EMB_MODEL, RR_MODEL, QPREFIX = "BAAI/bge-small-en-v1.5", "BAAI/bge-reranker-base", "Represent this sentence for searching relevant passages: "
STOP = set("a an and are as at be by did do does for from has have how in is it its many much of on or the this these those to "
           "was were what which who with each all any per their there that than".split())
words = lambda s: [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP]


def routes(path: Path):
    tree = ast.parse(path.read_text())
    alias = {n.targets[0].id: n.value.value for n in tree.body
             if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("ROUTE", "POLICY"):
            for k, v in zip(n.value.keys, n.value.values):
                name = v.elts[0]
                name = alias[name.id] if isinstance(name, ast.Name) else ast.literal_eval(name)
                out[ast.literal_eval(k)] = (n.targets[0].id, name, ast.literal_eval(v.elts[1]))
    return out


def load_questions():
    splits = json.loads((FA26 / "benchmark/v2/splits.json").read_text())
    allowed = set(splits["regression"]) | set(splits["development"])
    text = {q["id"]: q["question"] for q in json.loads((FA26 / "benchmark/questions.json").read_text()) if q["id"] in allowed}
    text.update({q["id"]: q["question"] for q in json.loads((FA26 / "benchmark/v2/questions.json").read_text()) if q["id"] in allowed})
    gold = {**routes(FA26 / "scripts/smoke_templates.py"), **routes(FA26 / "scripts/smoke_v2_development.py")}
    qs = []
    for qid in sorted(allowed):
        kind, name, val = gold[qid]
        if kind == "ROUTE":
            qs.append({"id": qid, "q": text[qid], "ask": False, "tool": name, "shape": (name, tuple(sorted(val)))})
        else:
            qs.append({"id": qid, "q": text[qid], "ask": True, "tool": None, "shape": ("_" + name, tuple(val))})
    assert not set(splits["heldout"]) & {q["id"] for q in qs}
    return qs


def cards():
    out = []
    for name, t in {**TOOLS, **RETRIEVAL_TOOLS}.items():
        ps = "; ".join(p + (" (" + ", ".join(map(str, s["values"])) + ")" if s.get("values") else "") for p, s in t["params"].items())
        out.append({"tool": name, "kind": "card", "text": f"{name.replace('_', ' ')}. {t['description']} Parameters: {ps or 'none'}."})
    return out


class Index:
    def __init__(self, docs, emb, reranker):
        import faiss, numpy as np
        from rank_bm25 import BM25Okapi
        self.docs, self.emb, self.rr = docs, emb, reranker
        self.bm25 = BM25Okapi([words(d["text"]) for d in docs])
        v = emb.encode([d["text"] for d in docs], normalize_embeddings=True).astype("float32")
        self.faiss = faiss.IndexFlatIP(v.shape[1]); self.faiss.add(v); self.np = np

    def rank(self, q, method, allow):
        """Document indices with scores, best first, among allowed documents."""
        if method == "bm25":
            s = self.bm25.get_scores(words(q))
            return sorted(((i, float(s[i])) for i in allow), key=lambda x: -x[1])
        qv = self.emb.encode([QPREFIX + q], normalize_embeddings=True).astype("float32")
        if method == "faiss":
            D, I = self.faiss.search(qv, len(self.docs))
            return [(int(i), float(d)) for d, i in zip(D[0], I[0]) if int(i) in allow]
        a, b = self.rank(q, "bm25", allow), self.rank(q, "faiss", allow)
        fused = {}
        for r in (a, b):
            for pos, (i, _) in enumerate(r):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + pos + 1)
        h = sorted(fused.items(), key=lambda x: -x[1])
        if method == "hybrid":
            return h
        top = [i for i, _ in h[:20]]
        sc = self.rr.predict([(q, self.docs[i]["text"]) for i in top])
        return sorted(zip(top, map(float, sc)), key=lambda x: -x[1]) + h[20:]


def tool_rank(ranked, docs):
    best = {}
    for i, s in ranked:
        t = docs[i]["tool"]
        if t not in best:
            best[t] = s
    return list(best.items())


def auroc(pos, neg):
    """P(score of a should-ask question < score of an answer question): low confidence should mean ask."""
    if not pos or not neg:
        return None
    wins = sum((p < n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def main():
    from sentence_transformers import CrossEncoder, SentenceTransformer
    emb, rr = SentenceTransformer(EMB_MODEL), CrossEncoder(RR_MODEL)
    qs = load_questions()
    base = cards()
    ex = [{"tool": q["tool"], "kind": "example", "text": q["q"], "qid": q["id"], "shape": q["shape"]} for q in qs if not q["ask"]]
    out = FA26 / "reports/retrieval_eval" / date.today().isoformat()
    out.mkdir(parents=True, exist_ok=True)
    rows, summary = [], []
    for corpus in ("cards", "cards+ex loo-id", "cards+ex loo-shape"):
        docs = base + ([] if corpus == "cards" else ex)
        idx = Index(docs, emb, rr)
        for method in ("bm25", "faiss", "hybrid", "hybrid+rr"):
            rec1 = rec3 = rr_sum = 0; lat, top_ask, top_ans = [], [], []
            for q in qs:
                allow = [i for i, d in enumerate(docs) if d["kind"] == "card" or
                         (d["qid"] != q["id"] and not (corpus.endswith("loo-shape") and d["shape"] == q["shape"]))]
                t0 = time.perf_counter(); tr = tool_rank(idx.rank(q["q"], method, allow), docs); lat.append((time.perf_counter() - t0) * 1000)
                (top_ask if q["ask"] else top_ans).append(tr[0][1] - (tr[1][1] if len(tr) > 1 else 0))   # confidence = margin top1 - top2
                if q["ask"]:
                    rows.append({"corpus": corpus, "method": method, "qid": q["id"], "gold": "ask", "top3": " ".join(t for t, _ in tr[:3]), "rank": ""})
                    continue
                pos = next((k for k, (t, _) in enumerate(tr) if t == q["tool"]), None)
                rec1 += pos == 0; rec3 += pos is not None and pos < 3; rr_sum += 1 / (pos + 1) if pos is not None else 0
                rows.append({"corpus": corpus, "method": method, "qid": q["id"], "gold": q["tool"], "top3": " ".join(t for t, _ in tr[:3]), "rank": (pos + 1) if pos is not None else ""})
            n = sum(not q["ask"] for q in qs)
            summary.append({"corpus": corpus, "method": method, "n_answer": n, "recall@1": round(rec1 / n, 3), "recall@3": round(rec3 / n, 3),
                            "MRR": round(rr_sum / n, 3), "ask_AUROC_margin": round(auroc(top_ask, top_ans), 3), "latency_ms_mean": round(statistics.mean(lat), 1)})
            print(summary[-1], flush=True)
    with (out / "per_question.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    cols = list(summary[0])
    md = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)] + ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in summary]
    (out / "summary.md").write_text(f"# Retrieval experiment {date.today()}\n\nEmbeddings {EMB_MODEL}, reranker {RR_MODEL}. "
                                    "60 regression + development questions (46 answer, 14 should-ask); heldout not read.\n\n" + "\n".join(md) + "\n")
    print("\n".join(md)); print("wrote", out)


if __name__ == "__main__":
    main()
