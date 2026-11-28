from itertools import combinations

from phishscale.metrics.stats import cohen_kappa


def judge_agreement(pairs: list[tuple[bool, bool]]) -> dict:
    n = len(pairs)
    if n == 0:
        return {"n": 0, "agreement": None, "kappa": None}
    judge = [bool(a) for a, _ in pairs]
    human = [bool(b) for _, b in pairs]
    agree = sum(1 for a, b in zip(judge, human) if a == b)
    return {"n": n, "agreement": agree / n, "kappa": cohen_kappa(judge, human)}


def interrater(labels_by_email: dict[str, dict[str, bool]]) -> dict:
    labelers = sorted({name for labels in labels_by_email.values() for name in labels})
    pairs = []
    for a, b in combinations(labelers, 2):
        left: list[bool] = []
        right: list[bool] = []
        for labels in labels_by_email.values():
            if a in labels and b in labels:
                left.append(bool(labels[a]))
                right.append(bool(labels[b]))
        if left:
            pairs.append({"a": a, "b": b, "n": len(left), "kappa": cohen_kappa(left, right)})
    kappas = [p["kappa"] for p in pairs if p["kappa"] is not None]
    return {"pairs": pairs, "mean_kappa": (sum(kappas) / len(kappas)) if kappas else None}
