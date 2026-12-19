"""Retrieval evaluation: does the right policy section come back for each question?

Run:  python -m eval.retrieval_eval

Each question is labelled with the section that answers it. The script reports
hit rate @1 and @3 (is the right section first / in the top 3?) and MRR
(mean reciprocal rank). CI runs this too, so a change that makes retrieval worse
fails the build (see tests/test_retrieval.py).
"""

from retrieval import get_index

# (question an agent might ask, section that answers it)
LABELLED_QUERIES = [
    ("line item over 1000 needs manager approval", "EXP-1"),
    ("supplier split a purchase into several smaller lines", "EXP-1"),
    ("invoice total above 500 without a purchase order", "EXP-2"),
    ("is a PO reference needed", "EXP-2"),
    ("catering lunches for team offsite cost per person", "EXP-3"),
    ("can we pay for alcohol on a catering bill", "EXP-3"),
    ("dinner with a client limit per guest", "EXP-4"),
    ("hotel nightly rate in Dublin", "EXP-5"),
    ("flight booked in business class", "EXP-5"),
    ("invoice dated four months ago late submission", "EXP-6"),
    ("vendor not on the approved supplier list", "PRC-1"),
    ("what documents to onboard a new supplier", "PRC-2"),
    ("sole trader without registration details", "PRC-2"),
    ("same invoice number and amount already paid", "PRC-3"),
    ("SaaS subscription that renews automatically", "PRC-4"),
    ("cloud software licence needs IT approval", "PRC-4"),
    ("supplier asks to be paid in cash", "PRC-5"),
    ("change of bank account request", "PRC-5"),
    ("invoice missing the invoice number and address", "VAT-1"),
    ("supplier says they are VAT exempt", "VAT-2"),
    ("VAT amount does not match the rate", "VAT-3"),
    ("invoice in US dollars or sterling", "VAT-4"),
]


def evaluate(k: int = 3) -> dict:
    index = get_index()
    hits_at_1 = hits_at_k = 0
    reciprocal_ranks = []
    misses = []
    for question, expected in LABELLED_QUERIES:
        ids = [r["section_id"] for r in index.search(question, k=k)]
        rank = ids.index(expected) + 1 if expected in ids else None
        hits_at_1 += rank == 1
        hits_at_k += rank is not None
        reciprocal_ranks.append(1 / rank if rank else 0.0)
        if rank != 1:
            misses.append((question, expected, ids))
    n = len(LABELLED_QUERIES)
    return {
        "queries": n,
        "hit_rate_at_1": hits_at_1 / n,
        f"hit_rate_at_{k}": hits_at_k / n,
        "mrr": sum(reciprocal_ranks) / n,
        "not_ranked_first": misses,
    }


if __name__ == "__main__":
    result = evaluate()
    print(f"Queries:     {result['queries']}")
    print(f"Hit rate @1: {result['hit_rate_at_1']:.0%}")
    print(f"Hit rate @3: {result['hit_rate_at_3']:.0%}")
    print(f"MRR:         {result['mrr']:.2f}")
    for question, expected, got in result["not_ranked_first"]:
        print(f"  not first: {question!r} expected {expected}, got {got}")
