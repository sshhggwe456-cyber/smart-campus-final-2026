#!/usr/bin/env python3
"""Smart Campus - Intelligent University Campus Management System (simulated data).
Run:  python3 server.py   then open http://127.0.0.1:8000/   (standard library only)"""
import csv, hashlib, io, json, mimetypes, os, secrets, sys, threading, time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import database as db
import recommendations as rec
from ai_model import MODEL

STATIC = os.path.join(db.BASE_DIR, "static")
SESSION_TTL = 2 * 3600
COOKIE = "campus_session"

class App:
    def __init__(self, db_path=None, admin_password=None):
        self.conn = db.connect(db_path)
        db.init_db(self.conn, admin_password=admin_password)
        MODEL.fit(self.conn)
        self.fails = {}          # ip -> [count, first_ts]

    # ---------- auth ----------
    def session(self, headers):
        ck = headers.get("Cookie") or ""
        tok = None
        for part in ck.split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE: tok = v
        if not tok: return None
        h = hashlib.sha256(tok.encode()).hexdigest()
        row = self.conn.execute("SELECT s.*, u.username, u.role FROM admin_sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=?", (h,)).fetchone()
        if not row: return None
        if row["expires_at"] < db.now_s():
            self.conn.execute("DELETE FROM admin_sessions WHERE token_hash=?", (h,)); self.conn.commit(); return None
        return dict(row)

    def login(self, ip, username, password):
        f = self.fails.get(ip)
        if f and time.time() - f[1] > 60: f = None; self.fails.pop(ip, None)
        if f and f[0] >= 8: raise Err(429, "Too many failed attempts. Try again in a minute.")
        u = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        ok = bool(u) and db.verify_pw(password, u["salt"], u["password_hash"]) and u["role"] == "admin"
        if not ok:
            c = self.fails.setdefault(ip, [0, time.time()]); c[0] += 1
            raise Err(401, "Invalid username or password")
        self.fails.pop(ip, None)
        tok, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        exp = (datetime.now() + timedelta(seconds=SESSION_TTL)).strftime("%Y-%m-%d %H:%M:%S")
        self.conn.execute("DELETE FROM admin_sessions WHERE expires_at<?", (db.now_s(),))
        self.conn.execute("INSERT INTO admin_sessions VALUES(?,?,?,?,?)", (hashlib.sha256(tok.encode()).hexdigest(), u["id"], csrf, db.now_s(), exp))
        db.log(self.conn, u["username"], "login", None, "Administrator signed in")
        self.conn.commit()
        return tok, csrf, u["username"]

    def logout(self, sess):
        self.conn.execute("DELETE FROM admin_sessions WHERE csrf=?", (sess["csrf"],))
        db.log(self.conn, sess["username"], "logout", None, "Administrator signed out")
        self.conn.commit()

    # ---------- data views ----------
    def enriched(self, ftype):
        out = []
        for f in db.facility_rows(self.conn, ftype):
            fc = rec.forecast_today(f)
            hr = datetime.now().hour
            nxt = next((p for p in fc if p["hour"] > hr), None)
            f["forecast"] = fc
            f["next_hour"] = nxt
            f["best_times"] = rec.best_times(f)
            f["peak_hours"] = rec.peak_hours(f)
            out.append(f)
        return out

    def dashboard(self):
        facs = db.facility_rows(self.conn)
        by = lambda t: [f for f in facs if f["type"] == t]
        cls = by("classroom"); pk = by("parking"); cf = by("cafeteria"); lb = by("library"); cd = by("crowd")
        avg = lambda L: round(sum(x["pct"] for x in L) / len(L), 1) if L else 0
        pk_cap = sum(x["capacity"] for x in pk); pk_occ = sum(x["occupied"] for x in pk)
        recs = rec.build(self.conn)
        hr_d, hr_h = rec.now_ctx()
        trend = []
        for h in range(db.OPEN_HOUR, db.CLOSE_HOUR + 1):
            vals = []
            for f in facs:
                if f["type"] == "classroom": continue
                p = next(p for p in rec.forecast_today(f) if p["hour"] == h)
                vals.append(p["pct"])
            trend.append({"label": f"{h:02d}:00", "pct": round(sum(vals) / len(vals), 1)})
        last = self.conn.execute("SELECT MAX(updated_at) m FROM facilities").fetchone()["m"]
        busiest = sorted(facs, key=lambda f: -f["pct"])[:5]
        crowded = [f for f in facs if f["pct"] >= 75]
        return {
            "classrooms": {"total": len(cls), "reserved": sum(1 for c in cls if c["res_status"] == "Reserved"),
                           "available": sum(1 for c in cls if c["res_status"] == "Available")},
            "parking": {"avg_pct": avg(pk), "aggregate_pct": round(pk_occ * 100 / pk_cap, 1) if pk_cap else 0,
                        "free": pk_cap - pk_occ, "capacity": pk_cap},
            "cafeteria": {"avg_pct": avg(cf), "level": db.level(avg(cf))},
            "library": {"avg_pct": avg(lb), "level": db.level(avg(lb))},
            "busiest_zones": [{"name": z["name"], "type": z["type"], "pct": z["pct"], "level": z["level"]} for z in busiest],
            "facilities_total": len(facs), "facilities_crowded": len(crowded), "facilities_available": len(facs) - len(crowded),
            "recommendations": recs[:6], "chart": [{"name": f["name"], "type": f["type"], "pct": f["pct"], "level": f["level"]} for f in sorted(facs, key=lambda f: -f["pct"])],
            "trend": trend, "last_update": last, "server_time": db.now_s(), "simulated": True,
        }

    def classrooms(self, q="", status=""):
        rows = db.facility_rows(self.conn, "classroom")
        if q:
            ql = q.lower(); rows = [r for r in rows if ql in r["name"].lower() or ql in r["building"].lower() or ql in r["code"].lower()]
        if status:
            if status not in ("Available", "Reserved"): raise Err(400, "status must be Available or Reserved")
            rows = [r for r in rows if r["res_status"] == status]
        allr = db.facility_rows(self.conn, "classroom")
        for r in rows:
            r["alternatives"] = []
            if r["res_status"] == "Reserved":
                r["alternatives"] = [{"id": o["id"], "name": o["name"], "building": o["building"], "capacity": o["capacity"]}
                                     for o in allr if o["res_status"] == "Available" and o["capacity"] >= r["expected_students"]][:3]
        return rows

    def predict(self, fid, dow, hour):
        f = next((x for x in db.facility_rows(self.conn) if x["id"] == fid), None)
        if not f: raise Err(404, "Unknown facility")
        today, nowh = rec.now_ctx()
        day = MODEL.predict_day(fid, dow, live_pct=f["pct"] if dow == today else None, now_hour=nowh if dow == today else None)
        pt = next((p for p in day if p["hour"] == hour), None) if hour is not None else None
        if hour is not None and pt is None: raise Err(400, f"hour must be {db.OPEN_HOUR}..{db.CLOSE_HOUR}")
        ts = db.now_s()
        with db._lock:
            self.conn.executemany("INSERT OR REPLACE INTO predictions(facility_id,dow,hour,predicted_pct,level,model,created_at) VALUES(?,?,?,?,?,?,?)",
                                  [(fid, dow, p["hour"], p["pct"], p["level"], f"KNN k={MODEL.k}", ts) for p in day])
            self.conn.commit()
        srt = sorted(day, key=lambda p: p["pct"])
        return {"facility": {"id": f["id"], "name": f["name"], "type": f["type"], "capacity": f["capacity"], "current_pct": f["pct"]},
                "dow": dow, "day": rec.DAYS[dow], "point": pt, "curve": day,
                "best_times": sorted(srt[:3], key=lambda p: p["hour"]), "peak_times": sorted(srt[-3:], key=lambda p: p["hour"]),
                "live_adjusted": dow == today, "simulated": True}

    def _hist(self, ftype, days):
        if ftype and ftype not in db.TYPES: raise Err(400, "Unknown facility type")
        if days not in (7, 14, 35): raise Err(400, "days must be 7, 14 or 35")
        q = """SELECT h.*, f.name, f.type, f.capacity FROM historical_occupancy h JOIN facilities f ON f.id=h.facility_id
               WHERE h.day_index >= ?"""
        args = [db.HIST_DAYS - days]
        if ftype: q += " AND f.type=?"; args.append(ftype)
        return self.conn.execute(q + " ORDER BY h.day_index,h.hour,f.id", args).fetchall()

    def reports(self, ftype, days):
        rows = self._hist(ftype, days)
        if not rows: return {"empty": True}
        mean = lambda v: round(sum(v) / len(v), 1) if v else 0
        fac, typ, hourT, dowT, dayT, weekT = {}, {}, {}, {}, {}, {}
        maxd = db.HIST_DAYS - 1
        for r in rows:
            fac.setdefault((r["facility_id"], r["name"], r["type"]), []).append(r)
            typ.setdefault(r["type"], []).append(r["pct"])
            hourT.setdefault(r["type"], {}).setdefault(r["hour"], []).append(r["pct"])
            dowT.setdefault(r["type"], {}).setdefault(r["dow"], []).append(r["pct"])
            dayT.setdefault(r["obs_date"], {}).setdefault(r["type"], []).append(r["pct"])
            weekT.setdefault((maxd - r["day_index"]) // 7, {}).setdefault(r["type"], []).append(r["pct"])
        stats = []
        for (fid, name, t), rs in fac.items():
            pk = max(rs, key=lambda r: r["pct"])
            hh = {}
            for r in rs: hh.setdefault(r["hour"], []).append(r["pct"])
            ph = max(hh.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
            cur = next(f for f in db.facility_rows(self.conn) if f["id"] == fid)
            stats.append({"id": fid, "name": name, "type": t, "avg_pct": mean([r["pct"] for r in rs]), "max_pct": pk["pct"],
                          "min_pct": min(r["pct"] for r in rs), "peak_hour": f"{ph[0]:02d}:00", "current_pct": cur["pct"], "samples": len(rs)})
        cl = sorted([s for s in stats if s["type"] == "classroom"], key=lambda s: -s["avg_pct"])
        peaks = {t: sorted([{"hour": f"{h:02d}:00", "pct": mean(v)} for h, v in hourT[t].items()], key=lambda x: x["hour"]) for t in hourT}
        return {"empty": False, "days": days, "type": ftype or "all", "samples": len(rows), "simulated": True,
                "facility_stats": sorted(stats, key=lambda s: -s["avg_pct"]),
                "type_avg": {t: mean(v) for t, v in typ.items()},
                "parking_avg": mean(typ.get("parking", [])),
                "classrooms_most_used": cl[:3], "classrooms_least_used": cl[::-1][:3],
                "peak_by_type": {t: max(v, key=lambda x: x["pct"]) for t, v in peaks.items()},
                "hourly": peaks,
                "most_crowded": [s for s in sorted(stats, key=lambda s: -s["avg_pct"])][:5],
                "by_day": {t: [{"day": rec.DAYS[d][:3], "pct": mean(dowT[t][d])} for d in sorted(dowT[t])] for t in dowT},
                "by_week": [{"week": "This week" if w == 0 else f"{w} week(s) ago", "w": w, **{t: mean(v) for t, v in weekT[w].items()}} for w in sorted(weekT)],
                "timeseries": [{"date": d, **{t: mean(v) for t, v in dayT[d].items()}} for d in sorted(dayT)]}

    def csv_report(self, ftype, days):
        rows = self._hist(ftype, days)
        buf = io.StringIO(); w = csv.writer(buf)
        w.writerow(["# SIMULATED DATA - generated by Smart Campus prototype; not real University of Tabuk measurements"])
        w.writerow(["facility", "type", "date", "weekday", "hour", "occupied", "capacity", "occupancy_pct"])
        for r in rows:
            w.writerow([r["name"], r["type"], r["obs_date"], rec.DAYS[r["dow"]], f"{r['hour']:02d}:00", r["occupied"], r["capacity"], r["pct"]])
        return buf.getvalue()

class Err(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def make_handler(app):
    class H(BaseHTTPRequestHandler):
        server_version = "SmartCampus/1.0"
        def log_message(self, *a): pass
        # ---- helpers ----
        def send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
            if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False)
            if isinstance(body, str): body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            for k, v in (headers or {}).items(): self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)
        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536: raise Err(413, "Request too large")
            if n == 0: return {}
            try:
                d = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception: raise Err(400, "Invalid JSON body")
            if not isinstance(d, dict): raise Err(400, "JSON object expected")
            return d
        def check_origin(self):
            o = self.headers.get("Origin")
            if o and urlparse(o).netloc != self.headers.get("Host"): raise Err(403, "Cross-origin request rejected")
        def admin(self, write):
            s = app.session(self.headers)
            if not s: raise Err(401, "Administrator login required")
            if write:
                self.check_origin()
                if not secrets.compare_digest(self.headers.get("X-CSRF-Token") or "", s["csrf"]): raise Err(403, "Invalid CSRF token")
            return s
        # ---- dispatch ----
        def do_GET(self): self.route("GET")
        def do_POST(self): self.route("POST")
        def route(self, method):
            u = urlparse(self.path); p = u.path; q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                with db._lock:
                    if p.startswith("/api/"): self.api(method, p, q)
                    elif method == "GET": self.static(p)
                    else: raise Err(405, "Method not allowed")
            except Err as e:
                self.send(e.code, {"error": e.msg})
            except db.ValidationError as e:
                self.send(400, {"error": str(e)})
            except Exception as e:
                self.send(500, {"error": "Internal server error", "detail": type(e).__name__})
        def static(self, p):
            if p in ("/", ""): p = "/index.html"
            elif p.startswith("/static/"): p = p[len("/static"):]
            fp = os.path.normpath(os.path.join(STATIC, p.lstrip("/")))
            if not fp.startswith(STATIC + os.sep) or not os.path.isfile(fp): raise Err(404, "Not found")
            ct = mimetypes.guess_type(fp)[0] or "application/octet-stream"
            with open(fp, "rb") as fh: data = fh.read()
            self.send(200, data, ct + ("; charset=utf-8" if ct.startswith("text") or "javascript" in ct else ""))
        def api(self, m, p, q):
            def need(meth):
                if m != meth: raise Err(405, "Method not allowed")
            def i(name, default=None, lo=None, hi=None):
                v = q.get(name, default)
                if v is None: raise Err(400, f"Missing parameter: {name}")
                try: v = int(v)
                except Exception: raise Err(400, f"Invalid {name}")
                if (lo is not None and v < lo) or (hi is not None and v > hi): raise Err(400, f"{name} out of range")
                return v
            if p == "/api/health":
                need("GET"); return self.send(200, {"status": "ok", "mode": "SIMULATED DATA", "db": app.conn.execute("SELECT COUNT(*) c FROM facilities").fetchone()["c"] > 0, "model_trained": MODEL.fitted})
            if p == "/api/dashboard": need("GET"); return self.send(200, app.dashboard())
            if p == "/api/classrooms": need("GET"); return self.send(200, {"rooms": app.classrooms(q.get("q", ""), q.get("status", "")), "simulated": True})
            if p in ("/api/parking", "/api/cafeteria", "/api/library", "/api/crowd"):
                need("GET"); t = p.split("/")[-1]
                items = app.enriched(t)
                return self.send(200, {"items": items, "simulated": True, "schematic_map": t == "crowd"})
            if p == "/api/predict":
                need("GET"); today = datetime.now().weekday()
                hv = q.get("hour")
                return self.send(200, app.predict(i("facility_id"), i("dow", today, 0, 6), int(hv) if hv not in (None, "") and hv.lstrip("-").isdigit() else (None if hv in (None, "") else self._bad("hour"))))
            if p == "/api/model":
                need("GET"); names = {str(f["id"]): f["name"] for f in db.facility_rows(app.conn)}
                return self.send(200, {"report": MODEL.report, "facility_names": names, "facilities": [{"id": f["id"], "name": f["name"], "type": f["type"]} for f in db.facility_rows(app.conn)], "hours": [db.OPEN_HOUR, db.CLOSE_HOUR], "days": rec.DAYS})
            if p == "/api/recommendations": need("GET"); return self.send(200, {"items": rec.build(app.conn), "generated_at": db.now_s()})
            if p == "/api/reports": need("GET"); return self.send(200, app.reports(q.get("type") or None, i("days", 35)))
            if p == "/api/reports.csv":
                need("GET")
                return self.send(200, app.csv_report(q.get("type") or None, i("days", 35)), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="smart_campus_report_SIMULATED.csv"'})
            if p == "/api/auth/me":
                need("GET"); s = app.session(self.headers)
                return self.send(200, {"authenticated": bool(s), "username": s["username"] if s else None, "csrf": s["csrf"] if s else None})
            if p == "/api/auth/login":
                need("POST"); self.check_origin(); b = self.body()
                u, pw = b.get("username"), b.get("password")
                if not isinstance(u, str) or not isinstance(pw, str) or not u or not pw: raise Err(400, "Username and password are required")
                tok, csrf, name = app.login(self.client_address[0], u, pw)
                return self.send(200, {"ok": True, "username": name, "csrf": csrf},
                                 headers={"Set-Cookie": f"{COOKIE}={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_TTL}"})
            if p == "/api/auth/logout":
                need("POST"); self.check_origin(); s = app.session(self.headers)
                if s: app.logout(s)
                return self.send(200, {"ok": True}, headers={"Set-Cookie": f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
            if p == "/api/admin/logs":
                need("GET"); self.admin(False)
                rows = app.conn.execute("SELECT id,ts,username,action,facility_id,details FROM activity_logs ORDER BY id DESC LIMIT 100").fetchall()
                return self.send(200, {"logs": [dict(r) for r in rows]})
            if p.startswith("/api/admin/"):
                need("POST"); s = self.admin(True); b = self.body(); a = p.split("/")[-1]; user = s["username"]
                if a == "occupancy": db.set_occupancy(app.conn, user, b.get("facility_id"), b.get("occupied"))
                elif a == "reservation": db.set_reservation(app.conn, user, b.get("facility_id"), b.get("status"), b.get("start_time"), b.get("end_time"), b.get("expected_students", 0))
                elif a == "density": db.set_density(app.conn, user, b.get("type"), b.get("percent"))
                elif a == "scenario": db.apply_scenario(app.conn, user, b.get("name"))
                else: raise Err(404, "Unknown admin action")
                return self.send(200, {"ok": True, "dashboard": app.dashboard()})
            raise Err(404, "Unknown API route")
        def _bad(self, n): raise Err(400, f"Invalid {n}")
    return H

def create_server(db_path=None, host="127.0.0.1", port=8000, admin_password=None):
    app = App(db_path, admin_password)
    srv = ThreadingHTTPServer((host, port), make_handler(app)); srv.app = app
    return srv

if __name__ == "__main__":
    host = os.environ.get("CAMPUS_HOST", "127.0.0.1"); port = int(os.environ.get("CAMPUS_PORT") or os.environ.get("PORT") or 8000)
    srv = create_server(port=port, host=host)
    print(f"Smart Campus running (SIMULATED DATA)  ->  http://{host}:{port}/\nAdmin user: admin   (password: CAMPUS_ADMIN_PASSWORD env var, default shown in README)\nPress Ctrl+C to stop.")
    try: srv.serve_forever()
    except KeyboardInterrupt: print("\nStopped.")
