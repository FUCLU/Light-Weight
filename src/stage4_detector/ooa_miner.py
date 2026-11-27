"""
FP-Growth Association Rule Mining for OOA (Obfuscated Operation Actions).
Reproduces Table 6 (support=0.1, confidence=0.95) using mlxtend.
"""
import os
import json
import argparse
import pandas as pd
from typing import List, Dict


def mine_ooa_rules(transactions: List[List[str]], min_support: float = 0.1, min_confidence: float = 0.95, output_file: str = "results/table6_rules.json") -> dict:
    """
    Mine frequent AST node patterns & association rules via FP-Growth.
    Table 6 parameters from Li et al., CCS '19: support=0.1, confidence=0.95.
    """
    from mlxtend.preprocessing import TransactionEncoder
    from mlxtend.frequent_patterns import fpgrowth, association_rules

    if not transactions:
        print("[!] No transactions provided for FP-Growth.")
        return {}

    te = TransactionEncoder()
    te_ary = te.fit(transactions).transform(transactions)
    df = pd.DataFrame(te_ary, columns=te.columns_)

    # 1. Frequent Itemsets via FP-Growth
    frequent_itemsets = fpgrowth(df, min_support=min_support, use_colnames=True)
    if frequent_itemsets.empty:
        print("[!] No frequent itemsets found with min_support={min_support}.")
        return {}

    # 2. Association Rules
    rules = association_rules(frequent_itemsets, metric="confidence", min_threshold=min_confidence)

    rules_list = []
    for _, row in rules.iterrows():
        rules_list.append({
            "antecedents": list(row["antecedents"]),
            "consequents": list(row["consequents"]),
            "support": float(row["support"]),
            "confidence": float(row["confidence"]),
            "lift": float(row["lift"])
        })

    summary = {
        "Table 6 OOA Association Rules": {
            "Total Rules Mined": len(rules_list),
            "Min Support": min_support,
            "Min Confidence": min_confidence
        },
        "Rules": rules_list
    }

    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)

    return summary
