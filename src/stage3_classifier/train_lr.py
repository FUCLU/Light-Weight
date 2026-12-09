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
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.metrics import precision_recall_fscore_support, accuracy_score, confusion_matrix


def train_and_evaluate(features_csv: str, n_splits: int = 5, output_dir: str = "results") -> dict:
    """Train Logistic Regression and reproduce Table 4 evaluation metrics."""
    os.makedirs(output_dir, exist_ok=True)
    from src.stage3_classifier.feature_extractor import load_dataset
    X, y, groups = load_dataset(features_csv)

    # Map script-level IDs (e.g. 00050_0050_Invoke-WinUtilSponsors) to true GitHub repo from manifest_clean.jsonl if available
    manifest_cand = os.path.join(os.path.dirname(features_csv), "manifest_clean.jsonl")
    if groups is not None and os.path.exists(manifest_cand):
        stem_to_repo = {}
        try:
            with open(manifest_cand, "r", encoding="utf-8") as mf:
                for line in mf:
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    cp = rec.get("clean_path", "")
                    if cp and rec.get("repo"):
                        stem = os.path.splitext(os.path.basename(cp.replace("\\", "/")))[0]
                        stem_to_repo[stem] = rec["repo"]
            if stem_to_repo:
                groups = groups.map(lambda g: stem_to_repo.get(str(g), str(g)))
        except Exception:
            pass

    print(f"[*] Training on {len(X)} samples, {X.shape[1]} features.")

    n_unique_groups = int(groups.nunique()) if groups is not None else 0
    if groups is not None and n_unique_groups >= 2:
        eff_splits = min(n_splits, n_unique_groups)
        print(f"[*] Using GroupKFold (k={eff_splits}) across {n_unique_groups} repositories.")
        cv = GroupKFold(n_splits=eff_splits)
        splits = list(cv.split(X, y, groups))
    else:
        print("[!] Warning: insufficient repository groups, falling back to StratifiedKFold.")
        cv = StratifiedKFold(n_splits=min(n_splits, max(2, int(pd.Series(y).value_counts().min()))), shuffle=True, random_state=42)
        splits = list(cv.split(X, y))

    metrics = {"precision": [], "recall": [], "fpr": [], "f1": [], "accuracy": []}
    rf_metrics = {"precision": [], "recall": [], "fpr": [], "f1": [], "accuracy": []}

    best_model = None
    best_f1 = -1.0

    for fold, (train_idx, val_idx) in enumerate(splits, 1):
        X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
        X_val, y_val = X.iloc[val_idx], y.iloc[val_idx]

        model = Pipeline([
            ("scaler", StandardScaler()),
            ("lr", LogisticRegression(max_iter=2000, random_state=42, class_weight="balanced")),
        ])
        model.fit(X_tr, y_tr)
        preds = model.predict(X_val)

        p, r, f, _ = precision_recall_fscore_support(y_val, preds, average="binary", zero_division=0)
        acc = accuracy_score(y_val, preds)
        tn, fp, fn, tp = confusion_matrix(y_val, preds, labels=[0, 1]).ravel()
        fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

        metrics["precision"].append(p)
        metrics["recall"].append(r)
        metrics["fpr"].append(fpr)
        metrics["f1"].append(f)
        metrics["accuracy"].append(acc)

        if f > best_f1:
            best_f1 = f
            best_model = model

        rf = RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")
        rf.fit(X_tr, y_tr)
        rf_preds = rf.predict(X_val)
        rp, rr, rf1, _ = precision_recall_fscore_support(y_val, rf_preds, average="binary", zero_division=0)
        racc = accuracy_score(y_val, rf_preds)
        rtn, rfp, rfn, rtp = confusion_matrix(y_val, rf_preds, labels=[0, 1]).ravel()
        rfpr = rfp / (rfp + rtn) if (rfp + rtn) > 0 else 0.0
        rf_metrics["precision"].append(rp)
        rf_metrics["recall"].append(rr)
        rf_metrics["fpr"].append(rfpr)
        rf_metrics["f1"].append(rf1)
        rf_metrics["accuracy"].append(racc)

    summary = {
        "Table 4 Reproduction (CCS '19)": {
            "TPR (Recall)": float(np.mean(metrics["recall"])),
            "FPR": float(np.mean(metrics["fpr"])),
            "Precision": float(np.mean(metrics["precision"])),
            "Recall": float(np.mean(metrics["recall"])),
            "F1-Score": float(np.mean(metrics["f1"])),
            "Accuracy": float(np.mean(metrics["accuracy"])),
            "Misrouted Clean Rate": float(np.mean(metrics["fpr"])),
            "Missed Obf Rate": float(1.0 - np.mean(metrics["recall"])),
        },
        "Modern Baseline (Random Forest)": {
            "TPR (Recall)": float(np.mean(rf_metrics["recall"])),
            "FPR": float(np.mean(rf_metrics["fpr"])),
            "Precision": float(np.mean(rf_metrics["precision"])),
            "Recall": float(np.mean(rf_metrics["recall"])),
            "F1-Score": float(np.mean(rf_metrics["f1"])),
            "Accuracy": float(np.mean(rf_metrics["accuracy"])),
            "Misrouted Clean Rate": float(np.mean(rf_metrics["fpr"])),
            "Missed Obf Rate": float(1.0 - np.mean(rf_metrics["recall"])),
        },
        "_meta": {
            "n_samples": int(len(X)),
            "n_clean": int((y == 0).sum()),
            "n_obfuscated": int((y == 1).sum()),
            "n_features": int(X.shape[1]),
            "n_repos": n_unique_groups,
            "granularity_scope": "whole_script_static",
        },
    }

    # Save summary and weights
    summary_path = os.path.join(output_dir, "table4_results.json")
    with open(summary_path, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)

    csv_path = os.path.join(output_dir, "table4_results.csv")
    rows = []
    for m_name, m_metrics in summary.items():
        if m_name.startswith("_"):
            continue
        if isinstance(m_metrics, dict):
            for mk, mv in m_metrics.items():
                rows.append({"Model": m_name, "Metric": mk, "Value": mv})
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    if best_model is not None:
        lr_est = best_model.named_steps["lr"]
        scaler = best_model.named_steps["scaler"]
        scale = np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
        raw_coefs = lr_est.coef_[0] / scale
        raw_intercept = float(lr_est.intercept_[0] - np.sum(raw_coefs * scaler.mean_))
        weights_path = os.path.join(output_dir, "lr_weights.json")
        weights = {
            "intercept": raw_intercept,
            "coefficients": dict(zip(X.columns.tolist(), [float(c) for c in raw_coefs]))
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
