"""Rule-based recommendation engine driven by live (simulated) data + KNN forecasts.
Nothing here is static text: every message is computed from current state."""
from datetime import datetime, timedelta
import database as db
from ai_model import MODEL

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SEV = {"critical": 0, "warning": 1, "info": 2}

def now_ctx(now=None):
    now = now or datetime.now()
    return now.weekday(), now.hour

def forecast_today(f, now=None):
    dow, hr = now_ctx(now)
    return MODEL.predict_day(f["id"], dow, live_pct=f["pct"], now_hour=hr)

def best_times(f, n=3, now=None):
    """Lowest predicted hours: remaining hours today, otherwise tomorrow's full day."""
    now = now or datetime.now()
    dow, hr = now_ctx(now)
    day = MODEL.predict_day(f["id"], dow, live_pct=f["pct"], now_hour=hr)
    cand = [dict(p, day=DAYS[dow]) for p in day if p["hour"] > hr]
    if len(cand) < 2:
        t = (now + timedelta(days=1)).weekday()
        cand = [dict(p, day=DAYS[t] + " (tomorrow)") for p in MODEL.predict_day(f["id"], t)]
    cand.sort(key=lambda p: p["pct"])
    return sorted(cand[:n], key=lambda p: (p["day"], p["hour"]))

def peak_hours(f, n=3, dow=None):
    dow = now_ctx()[0] if dow is None else dow
    day = MODEL.predict_day(f["id"], dow)
    return sorted(sorted(day, key=lambda p: -p["pct"])[:n], key=lambda p: p["hour"])

def build(conn, now=None):
    now = now or datetime.now()
    facs = db.facility_rows(conn)
    recs = []
    def add(f, kind, sev, msg, alt=None):
        recs.append({"facility_id": f["id"] if f else None, "facility": f["name"] if f else None,
                     "kind": kind, "severity": sev, "message": msg, "alternative": alt})
    by = lambda t: [f for f in facs if f["type"] == t]
    for f in by("parking"):
        if f["pct"] >= 75:
            others = sorted([o for o in by("parking") if o["id"] != f["id"] and o["pct"] < f["pct"] and o["available"] > 0], key=lambda o: o["pct"])
            sev = "critical" if f["pct"] >= 90 else "warning"
            if others:
                o = others[0]
                add(f, "parking", sev, f"{f['name']} is {f['pct']}% full ({f['available']} spaces left). Use {o['name']} instead: {o['available']} spaces free ({o['pct']}% occupied).", o["name"])
            else:
                add(f, "parking", sev, f"{f['name']} is {f['pct']}% full ({f['available']} spaces left) and no less-crowded zone is available.")
    for f in by("classroom"):
        if f["res_status"] == "Reserved":
            alts = [o for o in by("classroom") if o["res_status"] == "Available" and o["capacity"] >= (f["expected_students"] or 0)]
            alts.sort(key=lambda o: o["capacity"])
            if alts:
                add(f, "classroom", "info", f"{f['name']} is reserved {f['start_time']}-{f['end_time']}. Available alternatives: " + ", ".join(f"{o['name']} (cap. {o['capacity']})" for o in alts[:3]) + ".", alts[0]["name"])
            else:
                add(f, "classroom", "warning", f"{f['name']} is reserved {f['start_time']}-{f['end_time']} and no available classroom fits {f['expected_students']} students.")
    for t, label in (("cafeteria", "cafeteria"), ("library", "library")):
        for f in by(t):
            fc = forecast_today(f, now)
            dow, hr = now_ctx(now)
            nxt = next((p for p in fc if p["hour"] > hr and p["pct"] >= 75), None)
            if f["pct"] >= 75:
                bt = best_times(f, 1, now)[0]
                sev = "critical" if f["pct"] >= 90 else "warning"
                add(f, t, sev, f"{f['name']} is {f['level']} ({f['pct']}%, {f['available']} free). Least crowded forecast time: {bt['day']} {bt['label']} (~{bt['pct']}%).", f"{bt['day']} {bt['label']}")
            elif nxt and hr >= db.OPEN_HOUR:
                add(f, t, "info", f"{f['name']} is {f['level']} now ({f['pct']}%) but is forecast to reach ~{nxt['pct']}% at {nxt['label']}. Visit before then.", None)
    for f in by("crowd"):
        if f["pct"] >= 75:
            calm = sorted([o for o in by("crowd") if o["id"] != f["id"]], key=lambda o: o["pct"])[0]
            add(f, "crowd", "critical" if f["pct"] >= 90 else "warning",
                f"ALERT: {f['name']} exceeds the occupancy threshold ({f['occupied']}/{f['capacity']}, {f['pct']}%). Quieter area: {calm['name']} ({calm['pct']}%).", calm["name"])
    if not recs:
        recs.append({"facility_id": None, "facility": None, "kind": "general", "severity": "info",
                     "message": "All monitored facilities are within normal occupancy. No action needed.", "alternative": None})
    recs.sort(key=lambda r: SEV[r["severity"]])
    ts = db.now_s()
    with db._lock:
        conn.execute("DELETE FROM recommendations")
        conn.executemany("INSERT INTO recommendations(facility_id,kind,severity,message,alternative,created_at) VALUES(?,?,?,?,?,?)",
                         [(r["facility_id"], r["kind"], r["severity"], r["message"], r["alternative"], ts) for r in recs])
        conn.commit()
    return recs
