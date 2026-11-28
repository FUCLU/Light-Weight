"""
Train Logistic Regression classifier with GroupKFold by Repo (CCS '19 Table 4).
Prevents repository-level data leakage and exports model weights to lr_weights.json.
"""
import os
import json
import argparse
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.metrics import precision_recall_fscore_support, accuracy_score, roc_auc_score


def train_and_evaluate(features_csv: str, n_splits: int = 5, output_dir: str = "results") -> dict:
    """Train Logistic Regression and reproduce Table 4 evaluation metrics."""
    os.makedirs(output_dir, exist_ok=True)
    from src.stage3_classifier.feature_extractor import load_dataset
    X, y, groups = load_dataset(features_csv)

    print(f"[*] Training on {len(X)} samples, {X.shape[1]} features.")
    
    if groups is not None:
        print(f"[*] Using GroupKFold across {len(groups.unique())} repositories.")
        cv = GroupKFold(n_splits=n_splits)
        splits = cv.split(X, y, groups)
    else:
        print("[!] Warning: 'repo' column not found, falling back to StratifiedKFold.")
        cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        splits = cv.split(X, y)

    metrics = {"precision": [], "recall": [], "f1": [], "accuracy": []}

    best_model = None
    best_f1 = -1.0

    for fold, (train_idx, val_idx) in enumerate(splits, 1):
        X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
        X_val, y_val = X.iloc[val_idx], y.iloc[val_idx]

        model = LogisticRegression(max_iter=1000, random_state=42, class_weight="balanced")
        model.fit(X_tr, y_tr)
        preds = model.predict(X_val)

        p, r, f, _ = precision_recall_fscore_support(y_val, preds, average="binary", zero_division=0)
        acc = accuracy_score(y_val, preds)

        metrics["precision"].append(p)
        metrics["recall"].append(r)
        metrics["f1"].append(f)
        metrics["accuracy"].append(acc)

        if f > best_f1:
            best_f1 = f
            best_model = model

    summary = {
        "Table 4 Reproduction": {
            "Precision": float(np.mean(metrics["precision"])),
            "Recall": float(np.mean(metrics["recall"])),
            "F1-Score": float(np.mean(metrics["f1"])),
            "Accuracy": float(np.mean(metrics["accuracy"]))
        }
    }

    # Save summary and weights
    summary_path = os.path.join(output_dir, "table4_results.json")
    with open(summary_path, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)

    csv_path = os.path.join(output_dir, "table4_results.csv")
    pd.DataFrame(list(summary["Table 4 Reproduction"].items()), columns=["Metric", "Value"]).to_csv(csv_path, index=False)

    if best_model is not None:
        weights_path = os.path.join(output_dir, "lr_weights.json")
        weights = {
            "intercept": float(best_model.intercept_[0]),
            "coefficients": dict(zip(X.columns.tolist(), [float(c) for c in best_model.coef_[0]]))
        }
        with open(weights_path, "w", encoding="utf-8") as fp:
            json.dump(weights, fp, indent=2)
        print(f"[+] Model weights saved to {weights_path}")

    print(f"[+] Evaluation summary saved to {summary_path}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train Logistic Regression for Table 4")
    parser.add_argument("--features", default="data/features.csv", help="Path to features CSV")
    parser.add_argument("--splits", type=int, default=5, help="Number of folds")
    parser.add_argument("--out-dir", default="results", help="Output directory")
    args = parser.parse_args()

    train_and_evaluate(args.features, args.splits, args.out_dir)
