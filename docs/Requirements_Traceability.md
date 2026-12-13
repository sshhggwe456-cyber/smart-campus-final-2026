# Requirements Traceability (requirement → implementation → test that actually ran)
API = `tests/test_api.py` test number; UI = `tests/test_browser.py` test name. Results: `docs/api_test_results.json`, `docs/browser_test_results.json`.

| Req | Implementation | Tests |
|---|---|---|
| 3.1 Dashboard (rooms, parking avg, cafeteria/library level, busiest areas, available/crowded counts, alerts, charts, last update; updates after simulation change) | `server.App.dashboard`, `static/app.js` VIEW.dashboard | API 03, 09, 19; UI-load dashboard, UI-edit occupancy reflected, UI-high/low scenarios |
| 3.2 Smart Classrooms (room, building, capacity, status, times, expected, search/filter, alternatives, control-panel updates) | `/api/classrooms`, VIEW.classrooms | API 11, 12; UI-classroom search/filter, UI-classroom reservation edit |
| 3.3 Smart Parking (capacity, occupied, free, %, colour, forecast, alternative, auto refresh 8 s) | `/api/parking`, `facilityCards` | API 09, 13, 14; UI-load parking, UI-edit occupancy |
| 3.4 Cafeteria (capacity, people, %, Low/Medium/High, peak times, chart, forecast, best time) | `/api/cafeteria` | API 13, 14; UI-load cafeteria |
| 3.5 Library (capacity, seats, %, level, forecast, least-crowded times, charts) | `/api/library` | API 13, 14; UI-load library |
| 3.6 Crowd Monitoring (5 areas, people, capacity, %, level, schematic map + disclaimer, alerts) | `/api/crowd`, VIEW.crowd | API 13; UI-crowd schematic map, UI-load crowd |
| 3.7 AI Prediction (history, preprocessing, train/holdout, feature selection, KNN, MAE, RMSE, baselines, no leakage, UI selectors, curve, best times, model info, real metrics, synthetic disclaimer) | `ai_model.py`, `/api/predict`, `/api/model`, VIEW.prediction | API 14, 15, 23; UI-prediction selection and model evaluation |
| 3.8 Recommendations (dynamic from current data + forecasts; parking, classroom, cafeteria, library, crowd alerts) | `recommendations.py` | API 16 |
| 3.9 Simulation Control (login/logout, edit occupancy, classroom status/reservation, cafeteria/library control, density, high/low scenario, reset, SQLite persistence, activity log, hashed passwords, sessions, server-side admin check, env password) | `database.py`, `server.py` auth + admin routes, VIEW.simulation | API 04–10, 19, 20, 22, 24, 25; UI-login (wrong/correct), UI-edit, UI-over-capacity, UI-scenarios, UI-logout |
| 3.10 Reports (parking avg, most/least used rooms, peak hours, crowded areas, per-facility stats, day/week comparison, time series, filters, CSV; from DB) | `/api/reports`, `/api/reports.csv`, VIEW.reports | API 17, 18; UI-reports filter + CSV download |
| 4 Database (10 tables, no negative/over-capacity values, persistence after restart) | `database.py` (CHECK constraints + validation) | API 02, 10, 24 |
| 5 UI (English, green identity, sidebar, cards, charts, icons, colours, responsive, no overlap, loading/empty/error states) | `static/*` | UI-sidebar navigation, UI-mobile responsive, UI-interactive chart tooltip; empty state in UI-classroom search; screenshots in `docs/screenshots` |
| 6 Testing (server start, DB, load pages, login ok/bad, logout, authorization, edits, persistence, invalid data, reservations, parking/library/cafeteria, dashboard, prediction, recommendations, reports, CSV, reset, errors, real browser) | `tests/` | all 25 API + 24 UI tests |
| 8 Run with `python3 server.py` at http://127.0.0.1:8000/, auto-created DB | `server.py` | API 01, 02 (fresh DB created automatically) |

## Not verified in this run (honest list)
* Execution on macOS and Windows and in Safari/Firefox/real phones (only Chromium on Linux).
* `start_windows.bat` and `start_mac_linux.sh` were not run on the target operating systems.
* Updated UML diagrams were not redrawn; differences are listed in `Chapter4_Evidence.md`.
* The existing report/PowerPoint were not edited (only evidence files supplied).
