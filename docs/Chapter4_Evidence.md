# Chapter 4 – Evidence (generated from the actual run; all data SIMULATED)

## 4.1 Introduction
Evidence below comes from running the delivered prototype: 17 simulated facilities, 8925 hourly simulated observations (35 days × 15 hours × 17 facilities). No real University of Tabuk data, sensors or students are involved.

## 4.2 Development Environment
Python 3.12 on Linux (code uses only the standard library; designed for Python 3.9+), SQLite, Chromium (Playwright) for UI tests. macOS/Windows launchers are provided but were **not executed on those operating systems** in this run.

## 4.3 Tools and Technologies
Python `http.server` (ThreadingHTTPServer) + REST/JSON; SQLite (10 tables); HTML5/CSS3/vanilla JS with inline SVG charts; pure-Python KNN regression; unittest; Playwright; matplotlib (charts for this document only).

## 4.4 System Implementation
Ten pages: Dashboard, Smart Classrooms, Smart Parking, Cafeteria Monitoring, Smart Library, Crowd Monitoring, AI Prediction, Smart Recommendations, Simulation Control, Reports & Analytics. Real screenshots: `docs/screenshots/` (desktop 1440 px: `01_dashboard.png` … `10_reports.png`, `09_simulation_admin.png`; mobile 390 px: `mobile_*.png`).
Default scenario values (simulated): 3 of 5 classrooms available; 82 of 290 parking spaces free; aggregate parking occupancy 71.7%.

## 4.5 System Testing
### Automated API/integration tests – 25 passed / 0 failed (run 2026-11-25 08:18:48)
| # | Test | Result |
|---|---|---|
| 1 | test_01_server_starts_health | PASS |
| 2 | test_02_database_connection_and_tables | PASS |
| 3 | test_03_all_ten_interfaces_load | PASS |
| 4 | test_04_login_valid | PASS |
| 5 | test_05_login_invalid_rejected | PASS |
| 6 | test_06_logout | PASS |
| 7 | test_07_admin_authorization | PASS |
| 8 | test_08_password_stored_hashed | PASS |
| 9 | test_09_modify_simulation_and_dashboard_updates | PASS |
| 10 | test_10_invalid_data_rejected | PASS |
| 11 | test_11_classroom_status_and_reservation | PASS |
| 12 | test_12_reservation_validation | PASS |
| 13 | test_13_parking_library_cafeteria_updates | PASS |
| 14 | test_14_prediction_valid_bounds | PASS |
| 15 | test_15_prediction_responds_to_scenario | PASS |
| 16 | test_16_recommendations_dynamic | PASS |
| 17 | test_17_reports_generation | PASS |
| 18 | test_18_csv_export | PASS |
| 19 | test_19_reset_defaults | PASS |
| 20 | test_20_activity_log | PASS |
| 21 | test_21_error_handling | PASS |
| 22 | test_22_login_rate_limit | PASS |
| 23 | test_23_knn_no_leakage_and_beats_baseline | PASS |
| 24 | test_24_persistence_after_restart | PASS |
| 25 | test_25_admin_password_env_change | PASS |

### Real-browser tests (Chromium headless via Playwright) – 24 passed / 0 failed (run 2026-11-25 08:19:35)
| # | Test | Result |
|---|---|---|
| 1 | UI-load dashboard | PASS |
| 2 | UI-load classrooms | PASS |
| 3 | UI-load parking | PASS |
| 4 | UI-load cafeteria | PASS |
| 5 | UI-load library | PASS |
| 6 | UI-load crowd | PASS |
| 7 | UI-load prediction | PASS |
| 8 | UI-load recommendations | PASS |
| 9 | UI-load reports | PASS |
| 10 | UI-sidebar navigation across 10 pages | PASS |
| 11 | UI-classroom search/filter + empty state | PASS |
| 12 | UI-prediction selection and model evaluation | PASS |
| 13 | UI-crowd schematic map (5 zones) + disclaimer | PASS |
| 14 | UI-login rejects wrong password | PASS |
| 15 | UI-login with correct credentials | PASS |
| 16 | UI-edit occupancy reflected on Parking + Dashboard | PASS |
| 17 | UI-over-capacity value rejected with error message | PASS |
| 18 | UI-classroom reservation edit reflected | PASS |
| 19 | UI-high/low scenarios, reset, activity log | PASS |
| 20 | UI-reports filter + CSV download | PASS |
| 21 | UI-logout | PASS |
| 22 | UI-interactive chart tooltip | PASS |
| 23 | UI-mobile responsive (390px): no overflow on 10 pages, menu opens | PASS |
| 24 | UI-no JavaScript/console errors in whole session | PASS |

Raw files: `docs/api_test_results.json`, `docs/browser_test_results.json`.

## 4.6 Results
### KNN model (computed by running `ai_model.py` on synthetic data)
| Measure | Value |
|---|---|
| Algorithm | KNN regression, inverse-square distance weighting, K = 18, features = hour, weekend |
| Selection | K and feature subset chosen on a validation block inside the training period only |
| Training observations | 7650 |
| Independent holdout observations | 1275 (last 5 days) |
| KNN MAE / RMSE | **2.61 / 3.26** percentage points |
| Baseline facility-hour mean MAE / RMSE | 8.52 / 11.3 |
| Baseline facility mean MAE / RMSE | 19.6 / 23.37 |
| MAE reduction vs facility-mean baseline | 86.7% |

Leakage control: test `test_23_knn_no_leakage_and_beats_baseline` corrupts the holdout rows and verifies the trained predictions are unchanged.
Charts: `docs/charts/fig_current_occupancy.png`, `fig_knn_forecast_parking_a.png`, `fig_model_vs_baseline.png`, `fig_hourly_profiles.png`, `fig_daily_trend.png`.

## 4.7 Discussion of Results
The model fits the periodic patterns the generator embeds (hour of day, weekend effect) and beats both baselines on unseen simulated days. Because the data were produced by the project, the low error shows the pipeline works, **not** real-world accuracy. Limitations: simulated data only; hourly resolution 07:00–21:00; Friday/Saturday treated as weekend (assumption); recommendations are explicit rules (not learned); browser tests ran on Chromium/Linux only (not Safari, Windows, macOS, real phones); demo authentication is not production grade.

## 4.8 Chapter Summary
All ten required interfaces were implemented against SQLite and the REST API, tested by 25 API tests and 24 real-browser tests, and a KNN model was trained and evaluated on a held-out simulated period.

## Differences to the existing draft report (update the report accordingly)
* Facilities: this build has 17 (5 classrooms, 3 parking, 2 cafeterias, 2 libraries, 5 crowd zones: Computing Building, Main Corridor, Library Area, Cafeteria Area, Campus Entrance) → 8925 observations. The draft report states 16 / 8,400.
* Model: K = 18 with features hour, weekend; MAE 2.61, RMSE 3.26. The draft report's 4.69 / 22.92 / K = 18 / 25 tests belong to a previous build and must be replaced by the figures above.
* Added vs Chapter 3 diagrams (technical necessity): admin login/session step before "Change simulation values" in Fig. 3.3 and an Administrator use case "Log in/out"; the Use Case diagram lets Staff view reports while this build exposes reports publicly (no staff role).
