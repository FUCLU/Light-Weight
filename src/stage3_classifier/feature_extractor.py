"""
Feature extraction & loading module for 76 AST features.
Aligns with Script2Vector.cs and Table 4 of Li et al., CCS '19.
"""
import os
import pandas as pd
import numpy as np
from typing import Tuple, List, Optional


def load_dataset(features_csv: str) -> Tuple[pd.DataFrame, pd.Series, Optional[pd.Series]]:
    """
    Load extracted feature matrix from CSV.
    Expected columns: 75 feature columns + 'label' + 'repo' (for GroupKFold).
    """
    if not os.path.exists(features_csv):
        raise FileNotFoundError(f"Feature CSV not found: {features_csv}")

    df = pd.read_csv(features_csv)
    
    label_col = "label" if "label" in df.columns else df.columns[-1]
    y = df[label_col]
    
    group_col = "repo" if "repo" in df.columns else None
    groups = df[group_col] if group_col else None
    
    drop_cols = [c for c in ["label", "repo", "script_name", "path"] if c in df.columns]
    X = df.drop(columns=drop_cols)
    
    return X, y, groups
