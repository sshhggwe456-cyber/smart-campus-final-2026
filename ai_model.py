"""Pure-Python KNN regression for occupancy forecasting (no external libraries).

Pipeline: load simulated history -> preprocess (feature encoding + min-max scaling fitted on
TRAIN only) -> chronological split (last HOLDOUT_DAYS days = independent test set) ->
feature-subset + K selection using a validation block carved out of the TRAIN period only ->
retrain on full train -> evaluate once on holdout (MAE, RMSE) against baselines.
"""
import math, threading
from datetime import datetime
from database import HIST_DAYS, HOLDOUT_DAYS, OPEN_HOUR, CLOSE_HOUR, WEEKEND, level

FEATURE_SETS = {
    "hour": ("hour",),
    "hour+weekend": ("hour", "weekend"),
    "hour+dow": ("hour", "dow"),
    "hour+dow+weekend": ("hour", "dow", "weekend"),
}
K_CANDIDATES = (5, 10, 18, 25)
VAL_DAYS = 5

def _vec(row, feats):
    d = {"hour": (row[1] - OPEN_HOUR) / (CLOSE_HOUR - OPEN_HOUR),   # min-max (fixed operating range)
         "dow": row[0] / 6.0, "weekend": 1.0 if row[0] in WEEKEND else 0.0}
    w = {"hour": 1.0, "dow": 0.6, "weekend": 1.0}
    return tuple(d[f] * w[f] for f in feats)

def _cells(rows):
    """rows: iterable of (dow,hour,pct) ordered oldest->newest. Returns {(dow,hour): [pct, newest first]}."""
    c = {}
    for dow, hour, pct in rows:
        c.setdefault((dow, hour), []).insert(0, pct)
    return c

def _knn(cells, q, k, feats):
    """Exact k-NN over individual training samples (grouped by identical feature cell for speed).
    Inverse-square distance weighted mean; ties inside a cell are broken by recency."""
    qv = _vec(q, feats)
    ds = sorted(((sum((a - b) ** 2 for a, b in zip(qv, _vec(cell, feats))), cell) for cell in cells), key=lambda t: t[0])
    num = den = 0.0; taken = 0
    for d2, cell in ds:
        w = 1.0 / (d2 + 1e-6)
        for y in cells[cell]:
            num += w * y; den += w; taken += 1
            if taken >= k: return num / den
    return num / den

def _metrics(y, p):
    n = len(y)
    mae = sum(abs(a - b) for a, b in zip(y, p)) / n
    rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(y, p)) / n)
    return mae, rmse

class OccupancyModel:
    def __init__(self):
        self.lock = threading.Lock()
        self.train = {}          # facility_id -> [(dow,hour,pct)]
        self.k = None; self.feats = None; self.report = None; self.fitted = False

    def fit(self, conn):
        with self.lock:
            rows = conn.execute("SELECT facility_id,day_index,dow,hour,pct FROM historical_occupancy ORDER BY day_index").fetchall()
            if not rows: raise RuntimeError("No historical data")
            max_day = max(r["day_index"] for r in rows)
            test_start = max_day - HOLDOUT_DAYS + 1
            val_start = test_start - VAL_DAYS
            by_f = {}
            for r in rows:
                by_f.setdefault(r["facility_id"], []).append(r)
            # --- feature / K selection: uses ONLY days < test_start ---
            sel = {}
            for fs_name, feats in FEATURE_SETS.items():
                for k in K_CANDIDATES:
                    ys, ps = [], []
                    for fid, rs in by_f.items():
                        tr = _cells((r["dow"], r["hour"], r["pct"]) for r in rs if r["day_index"] < val_start)
                        va = [r for r in rs if val_start <= r["day_index"] < test_start]
                        for r in va:
                            ps.append(_knn(tr, (r["dow"], r["hour"]), k, feats)); ys.append(r["pct"])
                    sel[(fs_name, k)] = _metrics(ys, ps)[0]
            (best_fs, best_k), best_val = min(sel.items(), key=lambda kv: kv[1])
            self.feats, self.k, self.fs_name = FEATURE_SETS[best_fs], best_k, best_fs
            # --- final training on whole train period, single evaluation on holdout ---
            self.train = {fid: _cells((r["dow"], r["hour"], r["pct"]) for r in rs if r["day_index"] < test_start) for fid, rs in by_f.items()}
            self.train_raw = {fid: [(r["dow"], r["hour"], r["pct"]) for r in rs if r["day_index"] < test_start] for fid, rs in by_f.items()}
            y, p, pb_fac, pb_hour = [], [], [], []
            per_fac = {}
            hour_mean = {}
            for fid, tr in self.train.items():
                raw = self.train_raw[fid]
                m = sum(t[2] for t in raw) / len(raw)
                hm = {}
                for t in raw: hm.setdefault(t[1], []).append(t[2])
                hour_mean[fid] = {h: sum(v) / len(v) for h, v in hm.items()}
                fy, fp = [], []
                for r in by_f[fid]:
                    if r["day_index"] >= test_start:
                        pr = _knn(tr, (r["dow"], r["hour"]), self.k, self.feats)
                        fy.append(r["pct"]); fp.append(pr)
                        y.append(r["pct"]); p.append(pr); pb_fac.append(m); pb_hour.append(hour_mean[fid][r["hour"]])
                per_fac[fid] = _metrics(fy, fp)
            mae, rmse = _metrics(y, p)
            bm, br = _metrics(y, pb_fac)
            hm_, hr_ = _metrics(y, pb_hour)
            n_train = sum(len(v) for v in self.train_raw.values())
            self.report = {
                "algorithm": "K-Nearest Neighbors Regression (inverse-square distance weighting, pure Python)",
                "k": self.k, "features": list(self.feats), "feature_set_name": best_fs,
                "feature_selection_note": "Feature subset and K were selected on a validation block taken from the TRAINING period only; the holdout was used once for final evaluation.",
                "selection_validation_mae": {f"{a} | K={b}": round(v, 2) for (a, b), v in sorted(sel.items(), key=lambda kv: kv[1])[:8]},
                "training_observations": n_train, "holdout_observations": len(y),
                "holdout_days": HOLDOUT_DAYS, "total_days": max_day + 1,
                "holdout_split": "Chronological: the last 5 simulated days (never used for fitting or selection)",
                "preprocessing": "Hour min-max scaled to [0,1], day-of-week/6, weekend flag (Fri/Sat); occupancy expressed as % of capacity; one model per facility",
                "mae": round(mae, 2), "rmse": round(rmse, 2),
                "baseline_facility_mean": {"mae": round(bm, 2), "rmse": round(br, 2)},
                "baseline_hour_mean": {"mae": round(hm_, 2), "rmse": round(hr_, 2)},
                "improvement_vs_facility_mean_pct": round((bm - mae) / bm * 100, 1),
                "per_facility_mae": {str(fid): round(v[0], 2) for fid, v in per_fac.items()},
                "unit": "percentage points of capacity",
                "disclaimer": "Results come from running the model on SYNTHETIC data generated by this project. They are NOT evidence of accuracy on real campus data.",
                "trained_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            self.fitted = True
            return self.report

    def predict_point(self, fid, dow, hour):
        if not self.fitted: raise RuntimeError("Model not trained")
        if fid not in self.train: raise KeyError("facility")
        if not (OPEN_HOUR <= hour <= CLOSE_HOUR): raise ValueError(f"hour must be {OPEN_HOUR}..{CLOSE_HOUR}")
        if not (0 <= dow <= 6): raise ValueError("dow must be 0..6")
        return max(0.0, min(100.0, _knn(self.train[fid], (dow, hour), self.k, self.feats)))

    def predict_day(self, fid, dow, live_pct=None, now_hour=None):
        """Predictions for every operating hour; optional decaying live adjustment from the
        current simulated occupancy (only for hours >= now_hour)."""
        out = []
        shift = 0.0
        if live_pct is not None and now_hour is not None and OPEN_HOUR <= now_hour <= CLOSE_HOUR:
            shift = live_pct - self.predict_point(fid, dow, now_hour)
        for h in range(OPEN_HOUR, CLOSE_HOUR + 1):
            base = self.predict_point(fid, dow, h)
            adj = 0.0
            if shift and h >= now_hour:
                adj = shift * (0.6 ** (h - now_hour))
            v = max(0.0, min(100.0, base + adj))
            out.append({"hour": h, "label": f"{h:02d}:00", "pct": round(v, 1), "base_pct": round(base, 1),
                        "adjusted": bool(adj), "level": level(v)})
        return out

MODEL = OccupancyModel()
