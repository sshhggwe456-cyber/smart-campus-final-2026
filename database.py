"""SQLite layer for Smart Campus (simulated data only)."""
import hashlib, hmac, os, random, secrets, sqlite3, threading
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "data", "smart_campus.db")
OPEN_HOUR, CLOSE_HOUR = 7, 21          # 15 hourly slots: 07:00 .. 21:00
HIST_DAYS = 35
HOLDOUT_DAYS = 5
WEEKEND = (4, 5)                        # Friday, Saturday (Python weekday)
TYPES = ("classroom", "parking", "cafeteria", "library", "crowd")
_lock = threading.RLock()

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS facilities(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  type TEXT NOT NULL CHECK(type IN ('classroom','parking','cafeteria','library','crowd')),
  zone TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity>0),
  occupied INTEGER NOT NULL CHECK(occupied>=0 AND occupied<=capacity),
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS classrooms(
  facility_id INTEGER PRIMARY KEY REFERENCES facilities(id) ON DELETE CASCADE,
  room_number TEXT NOT NULL, building TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS classroom_reservations(
  facility_id INTEGER PRIMARY KEY REFERENCES classrooms(facility_id) ON DELETE CASCADE,
  status TEXT NOT NULL CHECK(status IN ('Available','Reserved')),
  start_time TEXT, end_time TEXT, expected_students INTEGER NOT NULL DEFAULT 0 CHECK(expected_students>=0),
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS simulation_data(
  facility_id INTEGER PRIMARY KEY REFERENCES facilities(id) ON DELETE CASCADE,
  occupied INTEGER NOT NULL, res_status TEXT, res_start TEXT, res_end TEXT, expected_students INTEGER);
CREATE TABLE IF NOT EXISTS historical_occupancy(
  id INTEGER PRIMARY KEY, facility_id INTEGER NOT NULL REFERENCES facilities(id) ON DELETE CASCADE,
  obs_date TEXT NOT NULL, day_index INTEGER NOT NULL, dow INTEGER NOT NULL, hour INTEGER NOT NULL,
  occupied INTEGER NOT NULL, pct REAL NOT NULL, is_simulated INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_hist ON historical_occupancy(facility_id, day_index);
CREATE TABLE IF NOT EXISTS predictions(
  id INTEGER PRIMARY KEY, facility_id INTEGER NOT NULL REFERENCES facilities(id) ON DELETE CASCADE,
  dow INTEGER NOT NULL, hour INTEGER NOT NULL, predicted_pct REAL NOT NULL, level TEXT NOT NULL,
  model TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(facility_id,dow,hour));
CREATE TABLE IF NOT EXISTS recommendations(
  id INTEGER PRIMARY KEY, facility_id INTEGER REFERENCES facilities(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, severity TEXT NOT NULL, message TEXT NOT NULL, alternative TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  salt TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'admin');
CREATE TABLE IF NOT EXISTS admin_sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity_logs(
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, username TEXT NOT NULL, action TEXT NOT NULL,
  facility_id INTEGER, details TEXT NOT NULL);
"""

def now_s(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def connect(path=None):
    path = path or os.environ.get("CAMPUS_DB") or DEFAULT_DB
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path, check_same_thread=False, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()

def verify_pw(password, salt, h):
    return hmac.compare_digest(hash_pw(password, salt), h)

# ---------------- seed definitions ----------------
# (code, name, type, zone, capacity, baseline_pct)
FACILITIES = [
 ("CR-101","Room 101","classroom","Computing Building",40,0.70),
 ("CR-102","Room 102","classroom","Computing Building",35,0.0),
 ("CR-201","Room 201","classroom","Science Building",60,0.65),
 ("CR-202","Room 202","classroom","Science Building",50,0.0),
 ("CR-301","Lecture Hall 301","classroom","Main Hall",120,0.0),
 ("PK-A","Parking Zone A","parking","North Gate",120,0.917),
 ("PK-B","Parking Zone B","parking","East Gate",90,0.422),
 ("PK-C","Parking Zone C","parking","South Gate",80,0.75),
 ("CF-MAIN","Main Cafeteria","cafeteria","Student Center",150,0.806),
 ("CF-NORTH","North Cafe","cafeteria","Computing Building",60,0.338),
 ("LB-CEN","Central Library","library","Library Building",200,0.75),
 ("LB-SCI","Science Library","library","Science Building",80,0.445),
 ("CD-COMP","Computing Building","crowd","Zone 1",300,0.686),
 ("CD-CORR","Main Corridor","crowd","Zone 2",250,0.775),
 ("CD-LIB","Library Area","crowd","Zone 3",200,0.5),
 ("CD-CAF","Cafeteria Area","crowd","Zone 4",220,0.62),
 ("CD-ENT","Campus Entrance","crowd","Zone 5",180,0.481),
]
# classroom baseline reservations: code -> (start,end)
RES = {"CR-101":("08:00","10:00"),"CR-201":("10:00","12:00")}

PROFILE = {  # hourly shape per type, hour 7..21
 "classroom": lambda h: 0.15+0.75*max(0, 1-abs(h-11)/5.5),
 "parking":   lambda h: 0.10+0.72*max(0, 1-abs(h-10.5)/6.0),
 "cafeteria": lambda h: 0.10+0.30*max(0,1-abs(h-9)/2.0)+0.65*max(0,1-abs(h-13)/1.7),
 "library":   lambda h: 0.20+0.65*max(0,1-abs(h-15)/6.0),
 "crowd":     lambda h: 0.12+0.80*max(0,1-abs(h-12)/5.5),
}

def level(pct):
    return "Low" if pct < 40 else ("Medium" if pct < 75 else "High")

def _rng_hist(conn, rows):
    rnd = random.Random(2026)
    today = datetime.now().date()
    out = []
    for fid, typ, cap, bias in rows:
        fb = (bias - 0.6) * 0.15
        for di in range(HIST_DAYS):
            d = today - timedelta(days=HIST_DAYS - di)
            dow = d.weekday()
            wk = 0.55 if dow in WEEKEND else (1.0 if dow != 6 else 1.05)
            dayfac = 1 + rnd.uniform(-0.04, 0.04)
            for h in range(OPEN_HOUR, CLOSE_HOUR + 1):
                v = PROFILE[typ](h) * wk * dayfac + fb + rnd.gauss(0, 0.03)
                v = min(0.98, max(0.0, v))
                occ = int(round(v * cap))
                out.append((fid, d.isoformat(), di, dow, h, occ, round(occ * 100.0 / cap, 2)))
    conn.executemany("INSERT INTO historical_occupancy(facility_id,obs_date,day_index,dow,hour,occupied,pct) VALUES(?,?,?,?,?,?,?)", out)

def init_db(conn, admin_user="admin", admin_password=None):
    admin_password = admin_password or os.environ.get("CAMPUS_ADMIN_PASSWORD", "CampusDemo2026!")
    with _lock:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM facilities").fetchone()[0] == 0:
            ts = now_s(); rows = []
            for code, name, typ, zone, cap, pct in FACILITIES:
                cur = conn.execute("INSERT INTO facilities(code,name,type,zone,capacity,occupied,updated_at) VALUES(?,?,?,?,?,?,?)",
                                   (code, name, typ, zone, cap, int(round(cap * pct)), ts))
                fid = cur.lastrowid; rows.append((fid, typ, cap, pct))
                if typ == "classroom":
                    bld = zone
                    conn.execute("INSERT INTO classrooms VALUES(?,?,?)", (fid, name, bld))
                    st, en = RES.get(code, (None, None))
                    status = "Reserved" if st else "Available"
                    exp = int(round(cap * pct)) if st else 0
                    conn.execute("INSERT INTO classroom_reservations VALUES(?,?,?,?,?,?)", (fid, status, st, en, exp, ts))
                    conn.execute("INSERT INTO simulation_data VALUES(?,?,?,?,?,?)", (fid, int(round(cap * pct)), status, st, en, exp))
                else:
                    conn.execute("INSERT INTO simulation_data VALUES(?,?,?,?,?,?)", (fid, int(round(cap * pct)), None, None, None, None))
            _rng_hist(conn, rows)
        # admin user (password hash synced with env var so it can be changed)
        u = conn.execute("SELECT * FROM users WHERE username=?", (admin_user,)).fetchone()
        if u is None:
            salt = secrets.token_hex(16)
            conn.execute("INSERT INTO users(username,password_hash,salt) VALUES(?,?,?)", (admin_user, hash_pw(admin_password, salt), salt))
        elif not verify_pw(admin_password, u["salt"], u["password_hash"]):
            salt = secrets.token_hex(16)
            conn.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (hash_pw(admin_password, salt), salt, u["id"]))
        conn.commit()

# ---------------- queries ----------------
def facility_rows(conn, ftype=None):
    q = """SELECT f.*, c.room_number, c.building, r.status AS res_status, r.start_time, r.end_time, r.expected_students
           FROM facilities f LEFT JOIN classrooms c ON c.facility_id=f.id
           LEFT JOIN classroom_reservations r ON r.facility_id=f.id"""
    args = ()
    if ftype:
        q += " WHERE f.type=?"; args = (ftype,)
    out = []
    for r in conn.execute(q + " ORDER BY f.id", args):
        d = dict(r)
        d["available"] = d["capacity"] - d["occupied"]
        d["pct"] = round(d["occupied"] * 100.0 / d["capacity"], 1)
        d["level"] = level(d["pct"])
        out.append(d)
    return out

def log(conn, username, action, fid, details):
    conn.execute("INSERT INTO activity_logs(ts,username,action,facility_id,details) VALUES(?,?,?,?,?)", (now_s(), username, action, fid, details))

class ValidationError(ValueError): pass

def _int(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float, str)): raise ValidationError(f"{name} must be an integer")
    try:
        f = float(v)
    except ValueError:
        raise ValidationError(f"{name} must be an integer")
    if f != int(f): raise ValidationError(f"{name} must be a whole number")
    return int(f)

def _hhmm(v, name):
    try:
        datetime.strptime(v, "%H:%M"); return v
    except Exception:
        raise ValidationError(f"{name} must be HH:MM")

def set_occupancy(conn, user, fid, occupied):
    with _lock:
        f = conn.execute("SELECT * FROM facilities WHERE id=?", (_int(fid, "facility_id"),)).fetchone()
        if not f: raise ValidationError("Unknown facility")
        occ = _int(occupied, "occupied")
        if occ < 0: raise ValidationError("Occupancy cannot be negative")
        if occ > f["capacity"]: raise ValidationError(f"Occupancy cannot exceed capacity ({f['capacity']})")
        conn.execute("UPDATE facilities SET occupied=?, updated_at=? WHERE id=?", (occ, now_s(), f["id"]))
        log(conn, user, "set_occupancy", f["id"], f"{f['name']}: {f['occupied']} -> {occ} (capacity {f['capacity']})")
        conn.commit()

def set_reservation(conn, user, fid, status, start=None, end=None, expected=0):
    with _lock:
        fid = _int(fid, "facility_id")
        c = conn.execute("SELECT f.*, r.status FROM facilities f JOIN classrooms c ON c.facility_id=f.id JOIN classroom_reservations r ON r.facility_id=f.id WHERE f.id=?", (fid,)).fetchone()
        if not c: raise ValidationError("Facility is not a classroom")
        if status not in ("Available", "Reserved"): raise ValidationError("status must be Available or Reserved")
        if status == "Reserved":
            if not start or not end: raise ValidationError("Reserved rooms need start and end time")
            _hhmm(start, "start_time"); _hhmm(end, "end_time")
            if end <= start: raise ValidationError("End time must be after start time")
            expected = _int(expected, "expected_students")
            if expected < 0 or expected > c["capacity"]: raise ValidationError(f"Expected students must be 0..{c['capacity']}")
        else:
            start = end = None; expected = 0
        conn.execute("UPDATE classroom_reservations SET status=?,start_time=?,end_time=?,expected_students=?,updated_at=? WHERE facility_id=?",
                     (status, start, end, expected, now_s(), fid))
        log(conn, user, "set_reservation", fid, f"{c['name']}: {c['status']} -> {status} {start or ''}-{end or ''} expected={expected}")
        conn.commit()

def set_density(conn, user, ftype, percent):
    with _lock:
        if ftype not in TYPES: raise ValidationError("Unknown facility type")
        p = _int(percent, "percent")
        if p < 0 or p > 100: raise ValidationError("Percent must be 0..100")
        for f in conn.execute("SELECT * FROM facilities WHERE type=?", (ftype,)).fetchall():
            conn.execute("UPDATE facilities SET occupied=?, updated_at=? WHERE id=?", (int(round(f["capacity"] * p / 100)), now_s(), f["id"]))
        log(conn, user, "set_density", None, f"All {ftype} facilities set to {p}% of capacity")
        conn.commit()

def apply_scenario(conn, user, name):
    with _lock:
        if name == "reset":
            for s in conn.execute("SELECT * FROM simulation_data").fetchall():
                conn.execute("UPDATE facilities SET occupied=?, updated_at=? WHERE id=?", (s["occupied"], now_s(), s["facility_id"]))
                if s["res_status"]:
                    conn.execute("UPDATE classroom_reservations SET status=?,start_time=?,end_time=?,expected_students=?,updated_at=? WHERE facility_id=?",
                                 (s["res_status"], s["res_start"], s["res_end"], s["expected_students"], now_s(), s["facility_id"]))
            log(conn, user, "reset", None, "All values restored to default baseline")
        elif name in ("high", "low"):
            rnd = random.Random(7 if name == "high" else 11)
            for f in conn.execute("SELECT * FROM facilities").fetchall():
                p = rnd.uniform(0.86, 0.99) if name == "high" else rnd.uniform(0.06, 0.28)
                occ = int(round(f["capacity"] * p))
                conn.execute("UPDATE facilities SET occupied=?, updated_at=? WHERE id=?", (occ, now_s(), f["id"]))
                if f["type"] == "classroom":
                    if name == "high":
                        conn.execute("UPDATE classroom_reservations SET status='Reserved',start_time='08:00',end_time='14:00',expected_students=?,updated_at=? WHERE facility_id=?", (occ, now_s(), f["id"]))
                    else:
                        conn.execute("UPDATE classroom_reservations SET status='Available',start_time=NULL,end_time=NULL,expected_students=0,updated_at=? WHERE facility_id=?", (now_s(), f["id"]))
            log(conn, user, f"scenario_{name}", None, f"{name.capitalize()}-crowd scenario applied to all facilities")
        else:
            raise ValidationError("Unknown scenario")
        conn.commit()
