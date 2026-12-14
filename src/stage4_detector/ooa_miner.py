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


def _norm_cmds(raw) -> Set[str]:
    """Normalize AST command collections, guarding against scalar strings or {} from PS 5.1 ConvertTo-Json."""
    if isinstance(raw, (list, tuple, set)):
        return {str(x) for x in raw if x}
    if isinstance(raw, str):
        s = raw.strip()
        return {s} if s else set()
    return set()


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

    mal_cmds = [list(_norm_cmds(r.get("commands"))) for r in records if r.get("category") == "malicious" and _norm_cmds(r.get("commands"))]
    all_idx: Dict[str, Set[int]] = defaultdict(set)
    mal_idx: Dict[str, Set[int]] = defaultdict(set)
    total_db = 0
    for r in records:
        cmds = _norm_cmds(r.get("commands"))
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
    """Match OOA rules against test records and report overall, granularity, scheme, and FN error taxonomy."""
    rule_sets = [set(r["antecedents"]) for r in rules if r.get("antecedents")]
    overall_pairs: List[Tuple[bool, bool]] = []
    by_gran: Dict[str, List[Tuple[bool, bool]]] = defaultdict(list)
    by_scheme: Dict[str, List[Tuple[bool, bool]]] = defaultdict(list)
    by_surface: Dict[str, List[Tuple[bool, bool]]] = defaultdict(list)
    fn_taxonomy = {
        "stage2_deob_failed": 0,
        "staged_cradle_short": 0,
        "ooa_coverage_gap": 0,
    }

    _cradle_tokens = {
        "downloadstring", "downloadfile", "downloaddata",
        "invoke-restmethod", "invoke-webrequest", "invoke-expression",
    }
    _obf_wrapper_tokens = {
        "frombase64string", "convertto-securestring", "ptrtostringauto",
        "ptrtostringuni", "gzipstream", "deflatestream",
    }

    for rec in test_records:
        cmds = _norm_cmds(rec.get("commands"))
        y_true = rec.get("category") == "malicious"
        y_pred = any(rs.issubset(cmds) for rs in rule_sets)
        overall_pairs.append((y_true, y_pred))

        gran = rec.get("granularity") or "unknown"
        by_gran[gran].append((y_true, y_pred))

        scheme = rec.get("scheme") or "original"
        by_scheme[scheme].append((y_true, y_pred))

        surface = rec.get("surface") or "disk_script"
        by_surface[surface].append((y_true, y_pred))

        if y_true and not y_pred:
            delivery = str(rec.get("delivery") or "")
            if not cmds or (cmds & _obf_wrapper_tokens) or (rec.get("stage_state") == "raw" and delivery in ("non_staged_encoded", "non_staged_compressed")):
                fn_taxonomy["stage2_deob_failed"] += 1
            elif delivery == "staged_cradle" or (len(cmds) <= 4 and bool(cmds & _cradle_tokens)):
                fn_taxonomy["staged_cradle_short"] += 1
            else:
                fn_taxonomy["ooa_coverage_gap"] += 1

    return {
        "overall": _compute_metrics(overall_pairs),
        "by_granularity": {k: _compute_metrics(v) for k, v in sorted(by_gran.items()) if v},
        "by_scheme": {k: _compute_metrics(v) for k, v in sorted(by_scheme.items()) if v},
        "by_surface": {k: _compute_metrics(v) for k, v in sorted(by_surface.items()) if v},
        "fn_error_taxonomy": fn_taxonomy,
    }


def _balanced_sample(recs: List[Dict], seed: int = 42) -> Optional[List[Dict]]:
    """Build a 1:1 balanced malicious/benign subset when benign outnumbers malicious."""
    import random
    mal = [r for r in recs if r.get("category") == "malicious"]
    ben = [r for r in recs if r.get("category") != "malicious"]
    if not mal or not ben or len(ben) <= int(len(mal) * 1.25):
        return None
    ben_copy = list(ben)
    random.Random(seed).shuffle(ben_copy)
    return mal + ben_copy[:len(mal)]


def evaluate_dual_track_ooa(
    records: List[Dict],
    output_rules_file: str = "results/evaluation/table6_rules.json",
    min_confidence: float = 0.90,
    min_mal_support: float = 0.03,
) -> Dict:
    """
    Run Track A (CCS '19 On-Disk / S1-S4) and Track B (Fileless & Non-Staged Telemetry)
    OOA rule mining and evaluation with Before-vs-After comparisons and FN taxonomy.
    """
    track_a = [r for r in records if (r.get("track") or "repro_ccs19") == "repro_ccs19"]
    track_b = [r for r in records if r.get("track") == "fileless_telemetry"]

    # --- Track A: Reproduction (CCS '19) ---
    tr_a = [r for r in track_a if r.get("split") in ("train", "val")] or track_a
    t6_a = mine_objective_ooa_rules(
        tr_a,
        min_support=None,
        min_confidence=min_confidence,
        min_mal_support=min_mal_support,
        output_file=output_rules_file,
    )
    rules_a = t6_a.get("Rules", [])

    test_clean = [r for r in track_a if r.get("split") == "test"]
    test_ids = {r.get("id") for r in test_clean if r.get("id")}
    obf_unseen = [
        r for r in track_a
        if r.get("split") == "obf_test" and (not test_ids or str(r.get("id", "")).rsplit("_S", 1)[0] in test_ids)
    ]
    deob_unseen = [
        r for r in track_a
        if r.get("split") == "deob_test" and (not test_ids or str(r.get("id", "")).rsplit("_S", 1)[0] in test_ids)
    ]

    eval_a_recs = (test_clean + deob_unseen) or track_a
    det_res = evaluate_ooa_detection(eval_a_recs, rules_a)
    if test_clean:
        det_res["test_clean"] = evaluate_ooa_detection(test_clean, rules_a)["overall"]
    if obf_unseen:
        det_res["obf_unseen_before"] = evaluate_ooa_detection(obf_unseen, rules_a)
    if deob_unseen:
        det_res["deob_unseen_after"] = evaluate_ooa_detection(deob_unseen, rules_a)
        det_res["deob_unseen"] = det_res["deob_unseen_after"]["overall"]

    bal_a = _balanced_sample(eval_a_recs)
    if bal_a:
        det_res["balanced_1to1"] = evaluate_ooa_detection(bal_a, rules_a)["overall"]

    # --- Track B: Fileless & Non-Staged Telemetry ---
    if track_b:
        # Build paired raw vs unwrapped views per record id
        by_id: Dict[str, Dict[str, Dict]] = defaultdict(dict)
        for r in track_b:
            by_id[str(r.get("id"))][str(r.get("stage_state") or "raw")] = r

        tb_train_unwrapped: List[Dict] = []
        tb_test_raw: List[Dict] = []
        tb_test_unwrapped: List[Dict] = []
        for _rid, views in by_id.items():
            raw_v = views.get("raw") or next(iter(views.values()))
            unw_v = views.get("unwrapped") or raw_v
            sp = raw_v.get("split", "train")
            if sp in ("train", "val"):
                tb_train_unwrapped.append(unw_v)
            elif sp == "test":
                tb_test_raw.append(raw_v)
                tb_test_unwrapped.append(unw_v)

        if tb_train_unwrapped and tb_test_unwrapped:
            # Include Track A train/val benign scripts (strictly zero overlap with test repos)
            # so OOA rule mining filters out generic .NET/PowerShell benign idioms.
            test_repos_b = {str(r.get("repo") or "") for r in tb_test_unwrapped if r.get("repo")}
            bg_benign = [
                r for r in tr_a
                if r.get("category") == "benign" and str(r.get("repo") or "") not in test_repos_b
            ]
            tb_rules_path = output_rules_file.replace(".json", "_track_b.json")
            t6_b = mine_objective_ooa_rules(
                tb_train_unwrapped + bg_benign,
                min_support=None,
                min_confidence=0.95,
                min_mal_support=min_mal_support,
                output_file=tb_rules_path,
            )
            rules_b = t6_b.get("Rules", [])
            raw_eval = evaluate_ooa_detection(tb_test_raw, rules_b)
            unw_eval = evaluate_ooa_detection(tb_test_unwrapped, rules_b)
            bal_b = _balanced_sample(tb_test_unwrapped)
            det_res["track_b_fileless"] = {
                "train_count": len(tb_train_unwrapped),
                "train_malicious": sum(1 for r in tb_train_unwrapped if r.get("category") == "malicious"),
                "rules_count": len(rules_b),
                "rules_top": rules_b[:10],
                "before_unwrap": raw_eval,
                "after_unwrap": unw_eval,
                "balanced_1to1": evaluate_ooa_detection(bal_b, rules_b)["overall"] if bal_b else None,
            }

    det_res["_meta"] = {
        "track_a_rules": len(rules_a),
        "track_a_train": len(tr_a),
        "track_b_records": len(track_b),
    }
    return {"rules_a": rules_a, "t6_summary": t6_a, "detection_report": det_res}
