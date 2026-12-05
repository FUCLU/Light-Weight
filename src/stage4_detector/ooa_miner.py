"""
Objective-Oriented Association (OOA) Rule Mining & Semantic-Aware Attack Detection.
Implements Section 5.1 & 5.2 (Table 3 & Table 6) from Li et al., CCS '19.
"""
import os
import json
from collections import defaultdict
from typing import List, Dict, Optional, Set, Tuple
import pandas as pd


def mine_ooa_rules(
    transactions: List[List[str]],
    min_support: float = 0.1,
    min_confidence: float = 0.95,
    output_file: str = "results/evaluation/table6_rules.json",
) -> dict:
    """Mine frequent AST node patterns & association rules via FP-Growth (generic)."""
    from mlxtend.preprocessing import TransactionEncoder
    from mlxtend.frequent_patterns import fpgrowth, association_rules

    if not transactions:
        return {}

    te = TransactionEncoder()
    te_ary = te.fit(transactions).transform(transactions)
    df = pd.DataFrame(te_ary, columns=te.columns_)

    frequent_itemsets = fpgrowth(df, min_support=min_support, use_colnames=True)
    if frequent_itemsets.empty:
        return {}

    rules = association_rules(frequent_itemsets, metric="confidence", min_threshold=min_confidence)
    rules_list = [
        {
            "antecedents": list(row["antecedents"]),
            "consequents": list(row["consequents"]),
            "support": float(row["support"]),
            "confidence": float(row["confidence"]),
            "lift": float(row["lift"]),
        }
        for _, row in rules.iterrows()
    ]

    summary = {
        "Table 6 OOA Association Rules": {
            "Total Rules Mined": len(rules_list),
            "Min Support": min_support,
            "Min Confidence": min_confidence,
        },
        "Rules": rules_list,
    }
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)
    return summary


def mine_objective_ooa_rules(
    records: List[Dict],
    min_support: Optional[float] = None,
    min_confidence: float = 0.90,
    min_mal_support: float = 0.03,
    max_len: int = 3,
    prune_supersets: bool = True,
    output_file: str = "results/evaluation/table6_rules.json",
) -> dict:
    """
    Mine Objective-Oriented Association (OOA) rules with Obj='malicious' (Section 5.1).
    Dynamically scales global support threshold to the malicious class ratio when min_support is None.
    """
    from mlxtend.preprocessing import TransactionEncoder
    from mlxtend.frequent_patterns import fpgrowth

    mal_cmds = [list(set(r.get("commands", []))) for r in records if r.get("category") == "malicious" and r.get("commands")]
    all_idx: Dict[str, Set[int]] = defaultdict(set)
    mal_idx: Dict[str, Set[int]] = defaultdict(set)
    total_db = 0
    for r in records:
        cmds = set(r.get("commands", []))
        if not cmds:
            continue
        idx = total_db
        total_db += 1
        is_mal = r.get("category") == "malicious"
        for cmd in cmds:
            all_idx[cmd].add(idx)
            if is_mal:
                mal_idx[cmd].add(idx)

    total_mal = len(mal_cmds)
    if not mal_cmds or total_db == 0:
        return {"Table 6 OOA Association Rules": {"Total Rules Mined": 0, "Mined From Data": 0}, "Rules": []}

    effective_mal_sup = max(min_mal_support, 3.0 / max(total_mal, 1))
    effective_mal_sup = min(max(effective_mal_sup, 0.01), 1.0)
    resolved_min_support = (
        round((effective_mal_sup * total_mal) / total_db, 6)
        if min_support is None
        else min_support
    )
    if min_support is not None:
        effective_mal_sup = min(max(effective_mal_sup, (min_support * total_db) / max(total_mal, 1)), 1.0)

    te = TransactionEncoder()
    df_mal = pd.DataFrame(te.fit(mal_cmds).transform(mal_cmds), columns=te.columns_)

    freq = fpgrowth(df_mal, min_support=effective_mal_sup, use_colnames=True, max_len=max_len)

    candidates = []
    for _, row in freq.iterrows():
        itemset = list(row["itemsets"])
        if not itemset:
            continue
        m_set = set.intersection(*(mal_idx[c] for c in itemset))
        a_set = set.intersection(*(all_idx[c] for c in itemset))
        cnt_mal = len(m_set)
        cnt_all = len(a_set)
        if cnt_all == 0 or cnt_mal == 0:
            continue
        sup = cnt_mal / total_db
        mal_sup = cnt_mal / total_mal
        conf = cnt_mal / cnt_all
        if sup >= resolved_min_support and mal_sup >= effective_mal_sup and conf >= min_confidence:
            candidates.append({
                "itemset": frozenset(itemset),
                "antecedents": sorted(itemset),
                "consequents": ["malicious"],
                "support": round(float(sup), 4),
                "mal_support": round(float(mal_sup), 4),
                "confidence": round(float(conf), 4),
                "mal_count": int(cnt_mal),
                "total_count": int(cnt_all),
                "source": "mined",
            })

    if prune_supersets:
        candidates.sort(key=lambda r: (len(r["antecedents"]), -r["confidence"], -r["mal_count"]))
        ooa_rules = []
        for cand in candidates:
            iset = cand["itemset"]
            if any(kept["itemset"].issubset(iset) for kept in ooa_rules):
                continue
            ooa_rules.append(cand)
    else:
        ooa_rules = candidates

    for r in ooa_rules:
        r.pop("itemset", None)

    ooa_rules.sort(key=lambda r: (r["mal_count"], r["confidence"], -len(r["antecedents"])), reverse=True)

    summary = {
        "Table 6 OOA Association Rules": {
            "Total Rules Mined": len(ooa_rules),
            "Mined From Data": len(ooa_rules),
            "Min Support (Global)": resolved_min_support,
            "Min Support (Malicious Class)": round(effective_mal_sup, 4),
            "Min Confidence": min_confidence,
            "Train Records": total_db,
            "Train Malicious": total_mal,
        },
        "Rules": ooa_rules,
    }
    out_dir = os.path.dirname(output_file)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)
    return summary


def _compute_metrics(rows: List[Tuple[bool, bool]]) -> Dict[str, float]:
    """Compute TP, FP, TN, FN, TPR, FPR, Precision, F1, Accuracy."""
    tp = sum(1 for y_true, y_pred in rows if y_true and y_pred)
    fp = sum(1 for y_true, y_pred in rows if not y_true and y_pred)
    tn = sum(1 for y_true, y_pred in rows if not y_true and not y_pred)
    fn = sum(1 for y_true, y_pred in rows if y_true and not y_pred)

    tpr = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = 2 * prec * tpr / (prec + tpr) if (prec + tpr) > 0 else 0.0
    acc = (tp + tn) / len(rows) if rows else 0.0
    return {
        "total": len(rows),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "tpr": round(tpr, 4),
        "fpr": round(fpr, 4),
        "precision": round(prec, 4),
        "f1": round(f1, 4),
        "accuracy": round(acc, 4),
    }


def evaluate_ooa_detection(test_records: List[Dict], rules: List[Dict]) -> Dict:
    """Match OOA rules against test records and report overall + dynamic granularity metrics."""
    rule_sets = [set(r["antecedents"]) for r in rules if r.get("antecedents")]
    overall_pairs: List[Tuple[bool, bool]] = []
    by_gran: Dict[str, List[Tuple[bool, bool]]] = defaultdict(list)

    for rec in test_records:
        cmds = set(rec.get("commands", []))
        y_true = rec.get("category") == "malicious"
        y_pred = any(rs.issubset(cmds) for rs in rule_sets)
        overall_pairs.append((y_true, y_pred))
        gran = rec.get("granularity") or "unknown"
        by_gran[gran].append((y_true, y_pred))

    return {
        "overall": _compute_metrics(overall_pairs),
        "by_granularity": {k: _compute_metrics(v) for k, v in sorted(by_gran.items()) if v},
    }
