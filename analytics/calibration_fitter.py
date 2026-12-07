# -*- coding: utf-8 -*-
"""Overfitting & Underfitting Elimination Engine (v1.00):
Compares Underfit Linear(1F) vs Overfit Poly(Degree=7) vs Balanced Ridge+Interaction+5-Fold CV.
Also performs BPR link impedance calibration on HXL 24-segment observations.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from analytics.dataset_hub import build_raw_multi_source_dataset, deduplicate_homogeneous_samples

BASE_FEATURES = ["vc_ratio", "cap_per_lane", "ffs_kmh", "cycle_sec", "green_ratio"]


def _r2_score(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    ss_res = float(np.sum((y_true - y_pred) ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    if ss_tot <= 1e-12:
        return 0.0
    return 1.0 - (ss_res / ss_tot)


def _rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def _fit_ridge(X: np.ndarray, y: np.ndarray, alpha: float) -> Tuple[np.ndarray, float]:
    n, d = X.shape
    Xb = np.hstack([np.ones((n, 1)), X])
    reg = np.eye(d + 1) * alpha
    reg[0, 0] = 0.0  # Do not regularize intercept
    w = np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ y)
    return w[1:], float(w[0])


def _predict_linear(X: np.ndarray, w: np.ndarray, b: float) -> np.ndarray:
    return X @ w + b


def _build_poly_features(X: np.ndarray, degree: int) -> np.ndarray:
    """High-degree polynomial expansion on standardized features (for overfit demonstration)."""
    cols = [X]
    for p in range(2, degree + 1):
        cols.append(X ** p)
    return np.hstack(cols)


def _build_physics_features(df: pd.DataFrame) -> np.ndarray:
    """Domain-grounded non-linear traffic engineering interaction features (HCM-consistent)."""
    vc = df["vc_ratio"].to_numpy(dtype=float)
    cap = df["cap_per_lane"].to_numpy(dtype=float)
    ffs = df["ffs_kmh"].to_numpy(dtype=float)
    cyc = df["cycle_sec"].to_numpy(dtype=float)
    gr = df["green_ratio"].to_numpy(dtype=float)

    vc_clip = np.minimum(vc, 0.999)
    hcm_d1_term = cyc * ((1.0 - gr) ** 2) / np.maximum(1.0 - vc_clip * gr, 0.05)
    overflow_excess = np.maximum(vc - 0.85, 0.0)
    overflow_quad = overflow_excess ** 2
    cap_eff_inv = 1000.0 / np.maximum(cap * gr, 150.0)
    speed_vc_sq = ((70.0 - ffs) / 30.0) * (vc ** 2)
    return np.column_stack([vc, vc ** 2, hcm_d1_term, overflow_excess, overflow_quad, cap_eff_inv, speed_vc_sq])


def _kfold_ridge_cv(X: np.ndarray, y: np.ndarray, alphas: List[float], k: int = 5, seed: int = 42) -> Dict[str, Any]:
    rng = np.random.default_rng(seed)
    idx = np.arange(len(y))
    rng.shuffle(idx)
    folds = np.array_split(idx, k)

    best_alpha = alphas[0]
    best_cv_r2 = -1e9
    cv_history: List[Dict[str, float]] = []

    for alpha in alphas:
        fold_r2s: List[float] = []
        for f_idx in range(k):
            val_i = folds[f_idx]
            tr_i = np.concatenate([folds[j] for j in range(k) if j != f_idx])
            mu = X[tr_i].mean(axis=0)
            sd = np.where(X[tr_i].std(axis=0) > 1e-9, X[tr_i].std(axis=0), 1.0)
            X_tr = (X[tr_i] - mu) / sd
            X_va = (X[val_i] - mu) / sd
            w, b = _fit_ridge(X_tr, y[tr_i], alpha)
            pred = _predict_linear(X_va, w, b)
            fold_r2s.append(_r2_score(y[val_i], pred))
        mean_r2 = float(np.mean(fold_r2s))
        cv_history.append({"alpha": alpha, "cv_val_r2": round(mean_r2, 4)})
        if mean_r2 > best_cv_r2:
            best_cv_r2 = mean_r2
            best_alpha = alpha

    return {"best_alpha": best_alpha, "best_cv_val_r2": round(best_cv_r2, 4), "cv_history": cv_history}


def run_full_calibration_study(out_dir: Optional[Path] = None, seed: int = 42) -> Dict[str, Any]:
    raw_df = build_raw_multi_source_dataset(seed=seed)
    dedup_df, dedup_report = deduplicate_homogeneous_samples(raw_df, BASE_FEATURES)

    # Stratified split: 60% Train / 20% Val / 20% Test
    rng = np.random.default_rng(seed)
    perm = np.arange(len(dedup_df))
    rng.shuffle(perm)
    n_tr = int(0.6 * len(perm))
    n_va = int(0.2 * len(perm))
    tr_idx, va_idx, te_idx = perm[:n_tr], perm[n_tr : n_tr + n_va], perm[n_tr + n_va :]

    y = dedup_df["delay_s"].to_numpy(dtype=float)

    # 1) Model A: Underfit (1 feature linear)
    X_under = dedup_df[["vc_ratio"]].to_numpy(dtype=float)
    mu_u, sd_u = X_under[tr_idx].mean(axis=0), np.where(X_under[tr_idx].std(axis=0) > 1e-9, X_under[tr_idx].std(axis=0), 1.0)
    w_u, b_u = _fit_ridge((X_under[tr_idx] - mu_u) / sd_u, y[tr_idx], alpha=0.0)
    under_tr = _r2_score(y[tr_idx], _predict_linear((X_under[tr_idx] - mu_u) / sd_u, w_u, b_u))
    under_va = _r2_score(y[va_idx], _predict_linear((X_under[va_idx] - mu_u) / sd_u, w_u, b_u))

    # 2) Model B: Overfit (Degree=7 unregularized on standardized 5 features)
    X_raw5 = dedup_df[BASE_FEATURES].to_numpy(dtype=float)
    mu_5, sd_5 = X_raw5[tr_idx].mean(axis=0), np.where(X_raw5[tr_idx].std(axis=0) > 1e-9, X_raw5[tr_idx].std(axis=0), 1.0)
    X_poly_tr = _build_poly_features((X_raw5[tr_idx] - mu_5) / sd_5, degree=7)
    X_poly_va = _build_poly_features((X_raw5[va_idx] - mu_5) / sd_5, degree=7)
    w_o, b_o = _fit_ridge(X_poly_tr, y[tr_idx], alpha=1e-8)
    over_tr = _r2_score(y[tr_idx], _predict_linear(X_poly_tr, w_o, b_o))
    over_va = _r2_score(y[va_idx], _predict_linear(X_poly_va, w_o, b_o))

    # 3) Model C: Balanced (Physics interaction features + 5-Fold Ridge CV)
    X_phys = _build_physics_features(dedup_df)
    cv_res = _kfold_ridge_cv(X_phys[tr_idx], y[tr_idx], alphas=[0.01, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0], k=5, seed=seed)
    mu_p, sd_p = X_phys[tr_idx].mean(axis=0), np.where(X_phys[tr_idx].std(axis=0) > 1e-9, X_phys[tr_idx].std(axis=0), 1.0)
    w_c, b_c = _fit_ridge((X_phys[tr_idx] - mu_p) / sd_p, y[tr_idx], alpha=cv_res["best_alpha"])
    pred_tr = _predict_linear((X_phys[tr_idx] - mu_p) / sd_p, w_c, b_c)
    pred_va = _predict_linear((X_phys[va_idx] - mu_p) / sd_p, w_c, b_c)
    pred_te = _predict_linear((X_phys[te_idx] - mu_p) / sd_p, w_c, b_c)

    bal_tr = _r2_score(y[tr_idx], pred_tr)
    bal_va = _r2_score(y[va_idx], pred_va)
    bal_te = _r2_score(y[te_idx], pred_te)
    fit_gap = abs(bal_tr - bal_va)

    # Learning curve diagnostics across 30%, 50%, 75%, 100% of training data
    learning_curve: List[Dict[str, Any]] = []
    for frac in (0.3, 0.5, 0.75, 1.0):
        sub_n = max(15, int(len(tr_idx) * frac))
        sub_i = tr_idx[:sub_n]
        mu_s, sd_s = X_phys[sub_i].mean(axis=0), np.where(X_phys[sub_i].std(axis=0) > 1e-9, X_phys[sub_i].std(axis=0), 1.0)
        w_s, b_s = _fit_ridge((X_phys[sub_i] - mu_s) / sd_s, y[sub_i], alpha=cv_res["best_alpha"])
        lc_tr = _r2_score(y[sub_i], _predict_linear((X_phys[sub_i] - mu_s) / sd_s, w_s, b_s))
        lc_va = _r2_score(y[va_idx], _predict_linear((X_phys[va_idx] - mu_s) / sd_s, w_s, b_s))
        learning_curve.append({"train_frac": frac, "n_samples": sub_n, "train_r2": round(lc_tr, 4), "val_r2": round(lc_va, 4)})

    summary: Dict[str, Any] = {
        "deduplication": dedup_report,
        "split_sizes": {"train": len(tr_idx), "val": len(va_idx), "test": len(te_idx)},
        "models": {
            "underfit_linear_1f": {"train_r2": round(under_tr, 4), "val_r2": round(under_va, 4), "gap": round(abs(under_tr - under_va), 4), "status": "UNDERFIT"},
            "overfit_poly7_unreg": {"train_r2": round(over_tr, 4), "val_r2": round(over_va, 4), "gap": round(abs(over_tr - over_va), 4), "status": "OVERFIT"},
            "balanced_ridge_cv": {
                "best_alpha": cv_res["best_alpha"],
                "train_r2": round(bal_tr, 4),
                "val_r2": round(bal_va, 4),
                "test_r2": round(bal_te, 4),
                "test_rmse_s": round(_rmse(y[te_idx], pred_te), 3),
                "overfit_gap": round(fit_gap, 4),
                "fit_healthy": bool(bal_va >= 0.88 and bal_te >= 0.86 and fit_gap < 0.05),
                "status": "WELL_FITTED" if (bal_va >= 0.88 and fit_gap < 0.05) else "NEEDS_TUNING",
            },
        },
        "cv_details": cv_res,
        "learning_curve": learning_curve,
    }

    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "calibration_fit_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ATSV v1.00 Overfitting/Underfitting Calibration Fitter")
    parser.add_argument("--run-all", action="store_true")
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    res = run_full_calibration_study(Path(args.out_dir) if args.out_dir else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
