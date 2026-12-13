"""Generates charts, model_results.json and Chapter 4/5 evidence from a FRESH temp database + the recorded test result files."""
import json, os, sys, tempfile, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import database as db, recommendations as rec
from ai_model import MODEL
D = os.path.join(ROOT, "docs"); CH = os.path.join(D, "charts"); os.makedirs(CH, exist_ok=True)
tmp = tempfile.mkdtemp(); conn = db.connect(os.path.join(tmp, "e.db")); db.init_db(conn); R = MODEL.fit(conn)
json.dump(R, open(os.path.join(D, "model_results.json"), "w"), indent=1)
facs = db.facility_rows(conn); G, A, RED, BL = "#0b5d3b", "#c99a1b", "#d64545", "#2b7bb9"
col = lambda l: {"Low": "#1f9d55", "Medium": "#e0a100", "High": RED}[l]
# 1 current occupancy
f = sorted(facs, key=lambda x: x["pct"]); plt.figure(figsize=(9, 6)); plt.barh([x["name"] for x in f], [x["pct"] for x in f], color=[col(x["level"]) for x in f])
plt.axvline(75, ls="--", c="gray"); plt.xlabel("Simulated occupancy (%)"); plt.title("Default scenario: current simulated occupancy"); plt.tight_layout(); plt.savefig(os.path.join(CH, "fig_current_occupancy.png"), dpi=150); plt.close()
# 2 KNN forecast Parking A (Wednesday, no live adjustment)
pa = next(x for x in facs if x["code"] == "PK-A"); cu = MODEL.predict_day(pa["id"], 2)
plt.figure(figsize=(9, 4)); plt.plot([p["label"] for p in cu], [p["pct"] for p in cu], "-o", c=G); plt.axhline(75, ls="--", c=A); plt.ylim(0, 100)
plt.title("KNN forecast – Parking Zone A (Wednesday, simulated)"); plt.ylabel("Predicted occupancy (%)"); plt.xticks(rotation=45); plt.tight_layout(); plt.savefig(os.path.join(CH, "fig_knn_forecast_parking_a.png"), dpi=150); plt.close()
# 3 model vs baselines
plt.figure(figsize=(7, 4)); names = ["KNN", "Baseline: facility-hour mean", "Baseline: facility mean"]
mae = [R["mae"], R["baseline_hour_mean"]["mae"], R["baseline_facility_mean"]["mae"]]; rm = [R["rmse"], R["baseline_hour_mean"]["rmse"], R["baseline_facility_mean"]["rmse"]]
import numpy as np; x = np.arange(3); plt.bar(x - .2, mae, .4, label="MAE", color=G); plt.bar(x + .2, rm, .4, label="RMSE", color=A); plt.xticks(x, names, rotation=12); plt.ylabel("Error (percentage points)")
for i, (a, b) in enumerate(zip(mae, rm)): plt.text(i - .2, a + .3, f"{a}", ha="center"); plt.text(i + .2, b + .3, f"{b}", ha="center")
plt.legend(); plt.title("Independent holdout (last 5 simulated days)"); plt.tight_layout(); plt.savefig(os.path.join(CH, "fig_model_vs_baseline.png"), dpi=150); plt.close()
# 4 hourly profiles + 5 daily trend from DB
rows = conn.execute("SELECT f.type,h.hour,AVG(h.pct) p FROM historical_occupancy h JOIN facilities f ON f.id=h.facility_id GROUP BY f.type,h.hour ORDER BY h.hour").fetchall()
plt.figure(figsize=(9, 4))
for t, c in (("cafeteria", RED), ("library", BL), ("parking", A), ("classroom", G), ("crowd", "#7a4fb5")):
    r = [x for x in rows if x["type"] == t]; plt.plot([f"{x['hour']:02d}:00" for x in r], [x["p"] for x in r], "-o", label=t, c=c)
plt.legend(); plt.ylabel("Average historical occupancy (%)"); plt.title("Hourly occupancy profile by facility type (simulated history)"); plt.xticks(rotation=45); plt.tight_layout(); plt.savefig(os.path.join(CH, "fig_hourly_profiles.png"), dpi=150); plt.close()
rows = conn.execute("SELECT f.type,h.obs_date d,AVG(h.pct) p FROM historical_occupancy h JOIN facilities f ON f.id=h.facility_id GROUP BY f.type,h.obs_date ORDER BY h.obs_date").fetchall()
plt.figure(figsize=(9, 4))
for t, c in (("cafeteria", RED), ("library", BL), ("parking", A)):
    r = [x for x in rows if x["type"] == t]; plt.plot([x["d"][5:] for x in r], [x["p"] for x in r], label=t, c=c)
plt.legend(); plt.xticks(rotation=90, fontsize=7); plt.ylabel("Daily average (%)"); plt.title("Daily average occupancy – 35 simulated days (weekends are Fri/Sat dips)"); plt.tight_layout(); plt.savefig(os.path.join(CH, "fig_daily_trend.png"), dpi=150); plt.close()
# evidence markdown
api = json.load(open(os.path.join(D, "api_test_results.json"))); br = json.load(open(os.path.join(D, "browser_test_results.json")))
names = {str(x["id"]): x["name"] for x in facs}; dash_pk = [x for x in facs if x["type"] == "parking"]; cap = sum(x["capacity"] for x in dash_pk); occ = sum(x["occupied"] for x in dash_pk)
tt = lambda L, a, b: "\n".join(f"| {a(i, t)} | {b(t)} | {t['result']} |" for i, t in enumerate(L, 1))
c4 = f"""# Chapter 4 – Evidence (generated from the actual run; all data SIMULATED)

## 4.1 Introduction
Evidence below comes from running the delivered prototype: {len(facs)} simulated facilities, {R['training_observations'] + R['holdout_observations']} hourly simulated observations ({R['total_days']} days × 15 hours × {len(facs)} facilities). No real University of Tabuk data, sensors or students are involved.

## 4.2 Development Environment
Python 3.12 on Linux (code uses only the standard library; designed for Python 3.9+), SQLite, Chromium (Playwright) for UI tests. macOS/Windows launchers are provided but were **not executed on those operating systems** in this run.

## 4.3 Tools and Technologies
Python `http.server` (ThreadingHTTPServer) + REST/JSON; SQLite (10 tables); HTML5/CSS3/vanilla JS with inline SVG charts; pure-Python KNN regression; unittest; Playwright; matplotlib (charts for this document only).

## 4.4 System Implementation
Ten pages: Dashboard, Smart Classrooms, Smart Parking, Cafeteria Monitoring, Smart Library, Crowd Monitoring, AI Prediction, Smart Recommendations, Simulation Control, Reports & Analytics. Real screenshots: `docs/screenshots/` (desktop 1440 px: `01_dashboard.png` … `10_reports.png`, `09_simulation_admin.png`; mobile 390 px: `mobile_*.png`).
Default scenario values (simulated): {sum(1 for x in facs if x['type']=='classroom' and x['res_status']=='Available')} of 5 classrooms available; {cap-occ} of {cap} parking spaces free; aggregate parking occupancy {round(occ*100/cap,1)}%.

## 4.5 System Testing
### Automated API/integration tests – {api['passed']} passed / {api['failed']} failed (run {api['run_at']})
| # | Test | Result |
|---|---|---|
{tt(api['tests'], lambda i, t: i, lambda t: t['id'])}

### Real-browser tests (Chromium headless via Playwright) – {br['passed']} passed / {br['failed']} failed (run {br['run_at']})
| # | Test | Result |
|---|---|---|
{tt(br['tests'], lambda i, t: i, lambda t: t['test'])}

Raw files: `docs/api_test_results.json`, `docs/browser_test_results.json`.

## 4.6 Results
### KNN model (computed by running `ai_model.py` on synthetic data)
| Measure | Value |
|---|---|
| Algorithm | KNN regression, inverse-square distance weighting, K = {R['k']}, features = {', '.join(R['features'])} |
| Selection | K and feature subset chosen on a validation block inside the training period only |
| Training observations | {R['training_observations']} |
| Independent holdout observations | {R['holdout_observations']} (last {R['holdout_days']} days) |
| KNN MAE / RMSE | **{R['mae']} / {R['rmse']}** percentage points |
| Baseline facility-hour mean MAE / RMSE | {R['baseline_hour_mean']['mae']} / {R['baseline_hour_mean']['rmse']} |
| Baseline facility mean MAE / RMSE | {R['baseline_facility_mean']['mae']} / {R['baseline_facility_mean']['rmse']} |
| MAE reduction vs facility-mean baseline | {R['improvement_vs_facility_mean_pct']}% |

Leakage control: test `test_23_knn_no_leakage_and_beats_baseline` corrupts the holdout rows and verifies the trained predictions are unchanged.
Charts: `docs/charts/fig_current_occupancy.png`, `fig_knn_forecast_parking_a.png`, `fig_model_vs_baseline.png`, `fig_hourly_profiles.png`, `fig_daily_trend.png`.

## 4.7 Discussion of Results
The model fits the periodic patterns the generator embeds (hour of day, weekend effect) and beats both baselines on unseen simulated days. Because the data were produced by the project, the low error shows the pipeline works, **not** real-world accuracy. Limitations: simulated data only; hourly resolution 07:00–21:00; Friday/Saturday treated as weekend (assumption); recommendations are explicit rules (not learned); browser tests ran on Chromium/Linux only (not Safari, Windows, macOS, real phones); demo authentication is not production grade.

## 4.8 Chapter Summary
All ten required interfaces were implemented against SQLite and the REST API, tested by {api['total']} API tests and {len(br['tests'])} real-browser tests, and a KNN model was trained and evaluated on a held-out simulated period.

## Differences to the existing draft report (update the report accordingly)
* Facilities: this build has {len(facs)} (5 classrooms, 3 parking, 2 cafeterias, 2 libraries, 5 crowd zones: Computing Building, Main Corridor, Library Area, Cafeteria Area, Campus Entrance) → {R['training_observations'] + R['holdout_observations']} observations. The draft report states 16 / 8,400.
* Model: K = {R['k']} with features {', '.join(R['features'])}; MAE {R['mae']}, RMSE {R['rmse']}. The draft report's 4.69 / 22.92 / K = 18 / 25 tests belong to a previous build and must be replaced by the figures above.
* Added vs Chapter 3 diagrams (technical necessity): admin login/session step before "Change simulation values" in Fig. 3.3 and an Administrator use case "Log in/out"; the Use Case diagram lets Staff view reports while this build exposes reports publicly (no staff role).
"""
open(os.path.join(D, "Chapter4_Evidence.md"), "w").write(c4)
c5 = f"""# Chapter 5 – Documented Information (all findings refer to the SIMULATED prototype)

## 5.1 Introduction
Findings below are limited to the locally runnable prototype and its synthetic dataset.

## 5.2 Project Summary
Python/SQLite/HTML-CSS-JS platform with ten modules, {len(facs)} simulated facilities, {R['training_observations'] + R['holdout_observations']} historical observations, KNN forecasting (K={R['k']}), rule-based recommendations, admin simulation control with activity log, reports with CSV export.

## 5.3 Main Findings
* {api['passed']}/{api['total']} API tests and {br['passed']}/{len(br['tests'])} real-browser tests passed in the recorded runs.
* KNN holdout MAE {R['mae']} pp / RMSE {R['rmse']} pp vs {R['baseline_facility_mean']['mae']} / {R['baseline_facility_mean']['rmse']} (facility-mean baseline) and {R['baseline_hour_mean']['mae']} / {R['baseline_hour_mean']['rmse']} (facility-hour baseline) – synthetic data only.

### Chapter 1 objectives vs. what was achieved
| Objective | Evidence | Verification |
|---|---|---|
| Monitor classroom status | Classrooms page, reservation edit, alternatives | API tests 03/11/12; browser tests |
| Parking occupancy/free spaces | Parking page, alternatives, forecast | API 09/13; browser edit test |
| Cafeteria & library crowd levels | Pages + forecasts + best times | API 13/14; browser load tests |
| Student density per area | Crowd page, schematic map, alerts | browser crowd test; API 13 |
| AI prediction from previous simulated data | KNN + holdout metrics | API 14/15/23 |
| Smart recommendations / alternatives | Rule engine, changes with scenario | API 16 |
| Simulation control panel | Login, edit, scenarios, reset, log | API 04–12, 19, 20, 24; browser tests |
| Single clear platform | One UI, 10 pages, responsive | browser navigation + mobile tests |
| Reports & statistics | Reports page + CSV | API 17/18; browser CSV test |
| Extensible to real data/IoT/cameras | Modular layers & REST API – **design only; no real integration done** | NOT verified |

## 5.4 Limitations
Synthetic data and parameters chosen by the project; no real sensors/cameras/databases; no claim of reduced waiting time or cost; browser testing only on Chromium/Linux (macOS Safari, Windows, physical phones not tested); `start_windows.bat` not executed; classroom "reservation" is a simulated record, not a booking system; demo credentials/local server not suitable for production; single-node SQLite.

## 5.5 Conclusion
The prototype meets its development goal as a tested proof of concept. Real-world benefit and real-data forecasting accuracy remain unverified.

## 5.6 Future Work and Recommendations
Obtain approvals and connect reservation APIs/IoT; retrain and evaluate on real data with time-based splits; privacy review; university SSO instead of demo credentials; add Safari/mobile/OS acceptance testing; extend facilities and add a Staff role if required by Chapter 3.
"""
open(os.path.join(D, "Chapter5_Evidence.md"), "w").write(c5)
shutil.rmtree(tmp); print("evidence generated", R["mae"], R["rmse"])
