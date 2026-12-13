# Chapter 5 – Documented Information (all findings refer to the SIMULATED prototype)

## 5.1 Introduction
Findings below are limited to the locally runnable prototype and its synthetic dataset.

## 5.2 Project Summary
Python/SQLite/HTML-CSS-JS platform with ten modules, 17 simulated facilities, 8925 historical observations, KNN forecasting (K=18), rule-based recommendations, admin simulation control with activity log, reports with CSV export.

## 5.3 Main Findings
* 25/25 API tests and 24/24 real-browser tests passed in the recorded runs.
* KNN holdout MAE 2.61 pp / RMSE 3.26 pp vs 19.6 / 23.37 (facility-mean baseline) and 8.52 / 11.3 (facility-hour baseline) – synthetic data only.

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
