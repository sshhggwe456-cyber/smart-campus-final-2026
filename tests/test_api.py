"""Automated integration tests: real HTTP server + real SQLite temp DB (never the demo DB)."""
import http.client, json, os, shutil, sys, tempfile, threading, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db, server as srv, recommendations as rec
from ai_model import OccupancyModel, MODEL

PW = "CampusDemo2026!"
TMP = tempfile.mkdtemp(prefix="campus_test_")
DBP = os.path.join(TMP, "test.db")

class Client:
    def __init__(self, port): self.port, self.cookie, self.csrf = port, None, None
    def req(self, method, path, body=None, headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        h = dict(headers or {})
        if self.cookie: h["Cookie"] = self.cookie
        data = raw
        if body is not None: data = json.dumps(body); h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse(); txt = r.read().decode("utf-8")
        sc = r.getheader("Set-Cookie")
        if sc and "campus_session=" in sc:
            v = sc.split(";")[0]; self.cookie = None if v.endswith("=") else v
        ct = r.getheader("Content-Type") or ""
        try: js = json.loads(txt) if "json" in ct else None
        except Exception: js = None
        return r.status, js, txt, r
    def get(self, p): return self.req("GET", p)
    def post(self, p, b=None, csrf=True):
        h = {"X-CSRF-Token": self.csrf} if (csrf and self.csrf) else {}
        return self.req("POST", p, b if b is not None else {}, h)
    def login(self, u="admin", p=PW):
        s, js, _, _ = self.req("POST", "/api/auth/login", {"username": u, "password": p})
        if s == 200: self.csrf = js["csrf"]
        return s, js

def start(admin_password=None):
    s = srv.create_server(DBP, port=0, admin_password=admin_password)
    t = threading.Thread(target=s.serve_forever, daemon=True); t.start()
    return s, Client(s.server_address[1])

def stop(s): s.shutdown(); s.server_close(); s.app.conn.close()

class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.s, cls.c = start()
    @classmethod
    def tearDownClass(cls):
        stop(cls.s); shutil.rmtree(TMP, ignore_errors=True)
    def fid(self, code): return self.s.app.conn.execute("SELECT id FROM facilities WHERE code=?", (code,)).fetchone()[0]
    def admin(self):
        c = Client(self.s.server_address[1]); self.assertEqual(c.login()[0], 200); return c
    def facs(self, t): return self.c.get("/api/" + t)[1]["items"]

    def test_01_server_starts_health(self):
        s, js, _, _ = self.c.get("/api/health")
        self.assertEqual(s, 200); self.assertEqual(js["status"], "ok"); self.assertTrue(js["model_trained"])
    def test_02_database_connection_and_tables(self):
        names = {r[0] for r in self.s.app.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        need = {"facilities", "classrooms", "classroom_reservations", "historical_occupancy", "simulation_data", "predictions", "recommendations", "users", "admin_sessions", "activity_logs"}
        self.assertTrue(need <= names, need - names)
        self.assertEqual(self.s.app.conn.execute("SELECT COUNT(*) FROM facilities").fetchone()[0], 17)
        self.assertEqual(self.s.app.conn.execute("SELECT COUNT(*) FROM historical_occupancy").fetchone()[0], 17 * 35 * 15)
    def test_03_all_ten_interfaces_load(self):
        s, _, html, _ = self.c.get("/"); self.assertEqual(s, 200)
        for f in ("/static/app.js", "/static/style.css"): self.assertEqual(self.c.get(f)[0], 200)
        js = self.c.get("/static/app.js")[2]
        for pid in ("dashboard", "classrooms", "parking", "cafeteria", "library", "crowd", "prediction", "recommendations", "simulation", "reports"):
            self.assertIn(f'["{pid}"', js)
        for ep in ("dashboard", "classrooms", "parking", "cafeteria", "library", "crowd", "predict?facility_id=1", "model", "recommendations", "reports", "auth/me"):
            self.assertEqual(self.c.get("/api/" + ep)[0], 200, ep)
    def test_04_login_valid(self):
        c = Client(self.s.server_address[1]); s, js = c.login(); self.assertEqual(s, 200); self.assertTrue(js["ok"])
        self.assertTrue(c.get("/api/auth/me")[1]["authenticated"])
    def test_05_login_invalid_rejected(self):
        c = Client(self.s.server_address[1])
        s, js = c.login("admin", "wrong"); self.assertEqual(s, 401); self.assertEqual(js["error"], "Invalid username or password")
        self.assertEqual(c.login("nobody", PW)[0], 401)
        self.assertEqual(c.req("POST", "/api/auth/login", {"username": "", "password": ""})[0], 400)
        self.assertEqual(c.req("POST", "/api/auth/login", raw="not json")[0], 400)
    def test_06_logout(self):
        c = self.admin(); self.assertEqual(c.post("/api/auth/logout")[0], 200)
        self.assertFalse(c.get("/api/auth/me")[1]["authenticated"])
    def test_07_admin_authorization(self):
        v = Client(self.s.server_address[1])
        self.assertEqual(v.post("/api/admin/occupancy", {"facility_id": 1, "occupied": 1})[0], 401)
        self.assertEqual(v.get("/api/admin/logs")[0], 401)
        a = self.admin()
        self.assertEqual(a.req("POST", "/api/admin/occupancy", {"facility_id": 6, "occupied": 5}, {})[0], 403)        # no CSRF
        self.assertEqual(a.req("POST", "/api/admin/occupancy", {"facility_id": 6, "occupied": 5}, {"X-CSRF-Token": a.csrf, "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(a.get("/api/admin/logs")[0], 200)
        # forged cookie
        f = Client(self.s.server_address[1]); f.cookie = "campus_session=forged"; f.csrf = "x"
        self.assertEqual(f.post("/api/admin/scenario", {"name": "high"})[0], 401)
    def test_08_password_stored_hashed(self):
        row = self.s.app.conn.execute("SELECT password_hash, salt FROM users WHERE username='admin'").fetchone()
        self.assertNotIn(PW, row[0]); self.assertEqual(len(row[0]), 64)
    def test_09_modify_simulation_and_dashboard_updates(self):
        a = self.admin(); pk = self.fid("PK-A")
        self.assertEqual(a.post("/api/admin/occupancy", {"facility_id": pk, "occupied": 30})[0], 200)
        z = [f for f in self.facs("parking") if f["id"] == pk][0]
        self.assertEqual((z["occupied"], z["available"], z["pct"], z["level"]), (30, 90, 25.0, "Low"))
        d = self.c.get("/api/dashboard")[1]
        self.assertEqual(d["parking"]["free"], 290 - (30 + 38 + 60)); a.post("/api/admin/scenario", {"name": "reset"})
    def test_10_invalid_data_rejected(self):
        a = self.admin(); pk = self.fid("PK-A")
        for bad in (-1, 121, 1000, "abc", 3.5, None, True):
            self.assertEqual(a.post("/api/admin/occupancy", {"facility_id": pk, "occupied": bad})[0], 400, bad)
        self.assertEqual(a.post("/api/admin/occupancy", {"facility_id": 9999, "occupied": 1})[0], 400)
        self.assertEqual(a.post("/api/admin/density", {"type": "parking", "percent": 150})[0], 400)
        self.assertEqual(a.post("/api/admin/density", {"type": "zoo", "percent": 50})[0], 400)
        self.assertEqual(a.post("/api/admin/scenario", {"name": "boom"})[0], 400)
        self.assertEqual(self.s.app.conn.execute("SELECT occupied FROM facilities WHERE id=?", (pk,)).fetchone()[0], 110)
    def test_11_classroom_status_and_reservation(self):
        a = self.admin(); r = self.fid("CR-102")
        s, _, _, _ = a.post("/api/admin/reservation", {"facility_id": r, "status": "Reserved", "start_time": "09:00", "end_time": "11:30", "expected_students": 30})
        self.assertEqual(s, 200)
        room = [x for x in self.c.get("/api/classrooms")[1]["rooms"] if x["id"] == r][0]
        self.assertEqual((room["res_status"], room["start_time"], room["end_time"], room["expected_students"]), ("Reserved", "09:00", "11:30", 30))
        self.assertTrue(room["alternatives"])
        self.assertEqual([x["id"] for x in self.c.get("/api/classrooms?status=Reserved")[1]["rooms"]].count(r), 1)
        self.assertEqual(len(self.c.get("/api/classrooms?q=zzzz")[1]["rooms"]), 0)
        self.assertEqual(self.c.get("/api/classrooms?status=Bad")[0], 400)
        a.post("/api/admin/reservation", {"facility_id": r, "status": "Available"})
        room = [x for x in self.c.get("/api/classrooms")[1]["rooms"] if x["id"] == r][0]
        self.assertEqual((room["res_status"], room["start_time"]), ("Available", None))
    def test_12_reservation_validation(self):
        a = self.admin(); r = self.fid("CR-102"); base = {"facility_id": r, "status": "Reserved", "start_time": "09:00", "end_time": "10:00", "expected_students": 10}
        for patch in ({"end_time": "08:00"}, {"start_time": "25:00"}, {"expected_students": 36}, {"expected_students": -1}, {"status": "Maybe"}, {"start_time": None}):
            self.assertEqual(a.post("/api/admin/reservation", {**base, **patch})[0], 400, patch)
        self.assertEqual(a.post("/api/admin/reservation", {**base, "facility_id": self.fid("PK-A")})[0], 400)
    def test_13_parking_library_cafeteria_updates(self):
        a = self.admin()
        for code, t, n in (("PK-B", "parking", 45), ("LB-SCI", "library", 20), ("CF-NORTH", "cafeteria", 59)):
            fid = self.fid(code); self.assertEqual(a.post("/api/admin/occupancy", {"facility_id": fid, "occupied": n})[0], 200)
            f = [x for x in self.facs(t) if x["id"] == fid][0]; self.assertEqual(f["occupied"], n)
        self.assertEqual([x for x in self.facs("cafeteria") if x["code"] == "CF-NORTH"][0]["level"], "High")
        a.post("/api/admin/density", {"type": "crowd", "percent": 90})
        self.assertTrue(all(f["pct"] >= 89.5 for f in self.facs("crowd")))
        a.post("/api/admin/scenario", {"name": "reset"})
    def test_14_prediction_valid_bounds(self):
        for f in self.c.get("/api/model")[1]["facilities"]:
            for dow in (0, 4):
                p = self.c.get(f"/api/predict?facility_id={f['id']}&dow={dow}&hour=12")[1]
                self.assertEqual(len(p["curve"]), 15); self.assertTrue(all(0 <= x["pct"] <= 100 for x in p["curve"]))
                self.assertIn(p["point"]["level"], ("Low", "Medium", "High")); self.assertEqual(len(p["best_times"]), 3)
        for q in ("facility_id=1&hour=6", "facility_id=1&hour=22", "facility_id=1&dow=9", "facility_id=1&hour=abc", "facility_id=zzz", "dow=1"):
            self.assertEqual(self.c.get("/api/predict?" + q)[0], 400, q)
        self.assertEqual(self.c.get("/api/predict?facility_id=9999&hour=9")[0], 404)
        self.assertGreater(self.s.app.conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)
    def test_15_prediction_responds_to_scenario(self):
        a = self.admin(); fid = self.fid("CF-MAIN"); dow = rec.now_ctx()[0]
        a.post("/api/admin/occupancy", {"facility_id": fid, "occupied": 5}); lo = self.c.get(f"/api/predict?facility_id={fid}&dow={dow}")[1]
        a.post("/api/admin/occupancy", {"facility_id": fid, "occupied": 150}); hi = self.c.get(f"/api/predict?facility_id={fid}&dow={dow}")[1]
        hr = rec.now_ctx()[1]
        if 7 <= hr <= 21: self.assertGreater(hi["curve"][hr - 7]["pct"], lo["curve"][hr - 7]["pct"])
        a.post("/api/admin/scenario", {"name": "reset"})
    def test_16_recommendations_dynamic(self):
        a = self.admin(); a.post("/api/admin/scenario", {"name": "reset"})
        r1 = self.c.get("/api/recommendations")[1]["items"]
        self.assertTrue(any(x["kind"] == "parking" and "Parking Zone A" in x["message"] and x["alternative"] for x in r1))
        self.assertTrue(any(x["kind"] == "classroom" and x["alternative"] for x in r1))
        a.post("/api/admin/scenario", {"name": "low"}); r2 = self.c.get("/api/recommendations")[1]["items"]
        self.assertNotEqual([x["message"] for x in r1], [x["message"] for x in r2]); self.assertFalse(any(x["severity"] == "critical" for x in r2))
        a.post("/api/admin/scenario", {"name": "high"}); r3 = self.c.get("/api/recommendations")[1]["items"]
        self.assertTrue(any(x["kind"] == "crowd" and x["severity"] == "critical" for x in r3))
        self.assertGreater(self.s.app.conn.execute("SELECT COUNT(*) FROM recommendations").fetchone()[0], 0)
        a.post("/api/admin/scenario", {"name": "reset"})
    def test_17_reports_generation(self):
        r = self.c.get("/api/reports?days=35")[1]
        self.assertFalse(r["empty"]); self.assertEqual(r["samples"], 8925)
        self.assertEqual(len(r["classrooms_most_used"]), 3); self.assertEqual(len(r["classrooms_least_used"]), 3)
        self.assertIn("cafeteria", r["peak_by_type"]); self.assertIn("library", r["peak_by_type"])
        self.assertEqual(len(r["timeseries"]), 35); self.assertEqual(len(r["by_week"]), 5)
        p = self.c.get("/api/reports?type=parking&days=7")[1]; self.assertEqual(set(p["type_avg"]), {"parking"}); self.assertEqual(p["samples"], 3 * 7 * 15)
        for q in ("days=5", "type=zoo", "days=abc"): self.assertEqual(self.c.get("/api/reports?" + q)[0], 400)
    def test_18_csv_export(self):
        s, _, txt, resp = self.c.get("/api/reports.csv?type=library&days=7")
        self.assertEqual(s, 200); self.assertIn("text/csv", resp.getheader("Content-Type")); self.assertIn("attachment", resp.getheader("Content-Disposition"))
        lines = txt.strip().splitlines(); self.assertIn("SIMULATED", lines[0]); self.assertTrue(lines[1].startswith("facility,type"))
        self.assertEqual(len(lines) - 2, 2 * 7 * 15)
    def test_19_reset_defaults(self):
        a = self.admin(); a.post("/api/admin/scenario", {"name": "high"}); a.post("/api/admin/scenario", {"name": "reset"})
        d = self.c.get("/api/dashboard")[1]; self.assertEqual((d["classrooms"]["reserved"], d["parking"]["free"]), (2, 82)); self.assertEqual(d["parking"]["aggregate_pct"], 71.7)
    def test_20_activity_log(self):
        a = self.admin(); a.post("/api/admin/occupancy", {"facility_id": self.fid("PK-C"), "occupied": 10})
        logs = a.get("/api/admin/logs")[1]["logs"]; self.assertTrue(any(l["action"] == "set_occupancy" and "Parking Zone C" in l["details"] and l["ts"] for l in logs))
        a.post("/api/admin/scenario", {"name": "reset"})
    def test_21_error_handling(self):
        self.assertEqual(self.c.get("/api/nope")[0], 404); self.assertEqual(self.c.get("/nothing.html")[0], 404)
        self.assertEqual(self.c.get("/static/../server.py")[0], 404); self.assertEqual(self.c.get("/static/%2e%2e/server.py")[0], 404)
        self.assertEqual(self.c.req("POST", "/api/dashboard", {})[0], 405)
        a = self.admin(); self.assertEqual(a.req("POST", "/api/admin/occupancy", raw="{bad", headers={"X-CSRF-Token": a.csrf})[0], 400)
        self.assertEqual(a.post("/api/admin/unknown", {})[0], 404)
    def test_22_login_rate_limit(self):
        app = self.s.app; app.fails.clear()
        c = Client(self.s.server_address[1]); codes = [c.login("admin", "bad")[0] for _ in range(10)]
        self.assertEqual(codes[:8], [401] * 8); self.assertEqual(codes[8], 429); app.fails.clear()
    def test_23_knn_no_leakage_and_beats_baseline(self):
        r = MODEL.report
        self.assertEqual(r["training_observations"], 17 * 30 * 15); self.assertEqual(r["holdout_observations"], 17 * 5 * 15)
        self.assertLess(r["mae"], r["baseline_facility_mean"]["mae"]); self.assertLess(r["rmse"], r["baseline_facility_mean"]["rmse"])
        self.assertGreaterEqual(r["rmse"], r["mae"])
        # leakage test: corrupt holdout rows in a copy -> trained predictions must not change
        shutil.copy(DBP, DBP + ".copy"); c2 = db.connect(DBP + ".copy")
        m1 = OccupancyModel(); m1.fit(c2); before = [m1.predict_point(f, 2, 10) for f in range(1, 18)]
        c2.execute("UPDATE historical_occupancy SET pct=99.9 WHERE day_index>=30"); c2.commit()
        m2 = OccupancyModel(); m2.fit(c2); after = [m2.predict_point(f, 2, 10) for f in range(1, 18)]
        self.assertEqual(before, after); self.assertGreater(m2.report["mae"], m1.report["mae"]); c2.close()
    def test_24_persistence_after_restart(self):
        a = self.admin(); fid = self.fid("LB-CEN")
        a.post("/api/admin/occupancy", {"facility_id": fid, "occupied": 77})
        a.post("/api/admin/reservation", {"facility_id": self.fid("CR-202"), "status": "Reserved", "start_time": "13:00", "end_time": "15:00", "expected_students": 22})
        stop(self.s); self.__class__.s, self.__class__.c = start()
        f = [x for x in self.facs("library") if x["id"] == fid][0]; self.assertEqual(f["occupied"], 77)
        room = [x for x in self.c.get("/api/classrooms")[1]["rooms"] if x["code"] == "CR-202"][0]
        self.assertEqual((room["res_status"], room["expected_students"]), ("Reserved", 22))
        self.assertEqual(self.s.app.conn.execute("SELECT COUNT(*) FROM historical_occupancy").fetchone()[0], 8925)  # not re-seeded
        a2 = self.admin(); a2.post("/api/admin/scenario", {"name": "reset"})
    def test_25_admin_password_env_change(self):
        stop(self.s); self.__class__.s, self.__class__.c = start(admin_password="Other#Pass9")
        c = Client(self.s.server_address[1]); self.assertEqual(c.login("admin", PW)[0], 401); self.assertEqual(c.login("admin", "Other#Pass9")[0], 200)
        stop(self.s); self.__class__.s, self.__class__.c = start()
        self.assertEqual(self.admin().get("/api/auth/me")[1]["authenticated"], True)

if __name__ == "__main__":
    unittest.main(verbosity=2)
