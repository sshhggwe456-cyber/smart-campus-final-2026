"""Real-browser (Chromium via Playwright) acceptance test + screenshot capture.
Requires: pip install playwright && playwright install chromium   (optional, not needed to run the app)"""
import json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as srv
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "docs", "screenshots"); os.makedirs(SHOTS, exist_ok=True)
PAGES = ["dashboard", "classrooms", "parking", "cafeteria", "library", "crowd", "prediction", "recommendations", "simulation", "reports"]
results = []; errors = []

def check(name, fn):
    try: fn(); results.append({"test": name, "result": "PASS"}); print("PASS", name)
    except Exception as e: results.append({"test": name, "result": "FAIL", "detail": str(e)[:300]}); print("FAIL", name, "->", str(e)[:300])

def main():
    tmp = tempfile.mkdtemp(); s = srv.create_server(os.path.join(tmp, "b.db"), port=0)
    threading.Thread(target=s.serve_forever, daemon=True).start(); base = f"http://127.0.0.1:{s.server_address[1]}"
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1440, "height": 900}); pg = ctx.new_page()
        # 401/400 console lines are the browser logging the deliberate negative tests (wrong password, over-capacity value)
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "status of 40" not in m.text else None); pg.on("pageerror", lambda e: errors.append(str(e)))
        def go(h): pg.goto(f"{base}/#{h}"); pg.wait_for_load_state("networkidle"); pg.wait_for_function("!document.querySelector('#view .spin')", timeout=15000); time.sleep(0.5)
        def ids(): return pg.evaluate("fetch('/api/model').then(r=>r.json()).then(j=>Object.fromEntries(j.facilities.map(f=>[f.name,f.id])))")
        def page_loads(h):
            def f():
                go(h); assert pg.inner_text("#title"), "no title"; txt = pg.inner_text("#view")
                assert "Something went wrong" not in txt and len(txt) > 40, txt[:100]
                assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), "horizontal overflow"
                pg.screenshot(path=os.path.join(SHOTS, f"{PAGES.index(h)+1:02d}_{h}.png"), full_page=True)
            return f
        for h in PAGES[:8] + ["reports"]: check(f"UI-load {h}", page_loads(h))
        def nav_all():
            go("dashboard")
            for i, h in enumerate(PAGES):
                pg.click(f'#nav a[data-id="{h}"]'); pg.wait_for_function(f"location.hash=='#{h}'"); time.sleep(0.4)
                assert pg.evaluate(f"document.querySelector('#nav a.on').dataset.id=='{h}'")
        check("UI-sidebar navigation across 10 pages", nav_all)
        def classrooms_filter():
            go("classrooms"); pg.select_option("#st", "Reserved"); time.sleep(0.8)
            rows = pg.locator("#list tbody tr").count(); assert rows == 2, rows
            pg.fill("#q", "zzzz"); time.sleep(0.8); assert "No classrooms match" in pg.inner_text("#list")
        check("UI-classroom search/filter + empty state", classrooms_filter)
        def pred():
            go("prediction"); pg.select_option("#pd", "2"); pg.select_option("#ph", "13"); pg.click("#go"); time.sleep(1)
            t = pg.inner_text("#out"); assert "Wednesday 13:00" in t and "%" in t and "Best times" in t
            assert "MAE" in pg.inner_text("#view") and "RMSE" in pg.inner_text("#view")
        check("UI-prediction selection and model evaluation", pred)
        def crowd_map():
            go("crowd"); assert "not a geographic map" in pg.inner_text("#view"); assert pg.locator("svg .zone").count() == 5
        check("UI-crowd schematic map (5 zones) + disclaimer", crowd_map)
        def login_bad():
            go("simulation"); pg.fill("#u", "admin"); pg.fill("#pw", "wrong"); pg.click("#lb"); time.sleep(1)
            assert "Invalid username or password" in pg.inner_text("#lerr")
        check("UI-login rejects wrong password", login_bad)
        def login_good():
            pg.fill("#pw", "CampusDemo2026!"); pg.click("#lb"); pg.wait_for_selector("#lo", timeout=10000)
            assert "Invalid username" not in pg.inner_text("#view"); assert "Admin: admin" in pg.inner_text("#who")
            pg.screenshot(path=os.path.join(SHOTS, "09_simulation_admin.png"), full_page=True)
        check("UI-login with correct credentials", login_good)
        def edit_and_sync():
            fid = ids()["Parking Zone C"]; pg.select_option("#sf", str(fid)); pg.fill("#so", "10"); pg.click("#sv"); time.sleep(1)
            go("parking"); assert "12.5%" in pg.inner_text("#view"), pg.inner_text("#view")[:300]
            go("dashboard"); exp = pg.evaluate("fetch('/api/dashboard').then(r=>r.json()).then(j=>j.parking.avg_pct+'%')")
            assert exp in pg.inner_text("#view"), exp
        check("UI-edit occupancy reflected on Parking + Dashboard", edit_and_sync)
        def invalid_edit():
            go("simulation"); fid = ids()["Parking Zone C"]; pg.select_option("#sf", str(fid)); pg.fill("#so", "999"); pg.click("#sv"); time.sleep(1)
            assert pg.locator(".toast.err").count() >= 1 and "exceed" in pg.inner_text(".toast.err").lower()
        check("UI-over-capacity value rejected with error message", invalid_edit)
        def reservation():
            go("simulation"); rid = ids()["Room 102"]; pg.select_option("#rf", str(rid)); pg.select_option("#rs", "Reserved"); pg.fill("#r1", "09:00"); pg.fill("#r2", "11:00"); pg.fill("#re", "20"); pg.click("#rv"); time.sleep(1)
            go("classrooms"); row = pg.locator("#list tbody tr", has_text="Room 102").inner_text(); assert "Reserved" in row and "09:00" in row and "20" in row, row
        check("UI-classroom reservation edit reflected", reservation)
        def wait_dash(cond):  # poll the real API until the server-side state matches (no blind sleeps)
            pg.wait_for_function("fetch('/api/dashboard').then(r=>r.json()).then(j=>" + cond + ")", timeout=15000)
        def scenarios():
            go("simulation")
            pg.click("#sh"); wait_dash("j.facilities_crowded>=15"); go("dashboard"); assert "Facilities crowded" in pg.inner_text("#view")
            go("simulation"); pg.click("#sl"); wait_dash("j.facilities_crowded==0")
            pg.click("#sr"); wait_dash("j.parking.free==82 && j.classrooms.reserved==2")
            pg.wait_for_function("document.querySelector('#logs').innerText.includes('scenario_high') && document.querySelector('#logs').innerText.includes('reset')", timeout=15000)
        check("UI-high/low scenarios, reset, activity log", scenarios)
        def reports_csv():
            go("reports"); pg.select_option("#ft", "parking"); pg.select_option("#fd", "7"); time.sleep(1.2)
            assert "Occupancy over time" in pg.inner_text("#view")
            with pg.expect_download() as dl: pg.click("#csv")
            path = dl.value.path(); txt = open(path, encoding="utf-8").read(); assert "SIMULATED" in txt.splitlines()[0] and len(txt.splitlines()) == 2 + 3 * 7 * 15
        check("UI-reports filter + CSV download", reports_csv)
        def logout():
            go("simulation"); pg.click("#lo"); pg.wait_for_selector("#lf", timeout=8000); assert "Visitor" in pg.inner_text("#who")
        check("UI-logout", logout)
        def tooltips():
            go("dashboard"); pg.locator("svg rect[data-tip]").first.hover(); time.sleep(0.3); assert pg.evaluate("+getComputedStyle(document.querySelector('#tip')).opacity") > 0.5
        check("UI-interactive chart tooltip", tooltips)
        # mobile
        m = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True); mp = m.new_page(); mp.on("pageerror", lambda e: errors.append(str(e)))
        def mobile():
            for h in PAGES:
                mp.goto(f"{base}/#{h}"); mp.wait_for_load_state("networkidle"); mp.wait_for_function("!document.querySelector('#view .spin')", timeout=15000); time.sleep(0.4)
                assert mp.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), f"overflow on {h}"
                if h in ("dashboard", "parking", "crowd"): mp.screenshot(path=os.path.join(SHOTS, f"mobile_{h}.png"))
            mp.click("#burger"); time.sleep(0.4); assert mp.evaluate("document.querySelector('#sidebar').classList.contains('open')")
        check("UI-mobile responsive (390px): no overflow on 10 pages, menu opens", mobile)
        check("UI-no JavaScript/console errors in whole session", lambda: (_ for _ in ()).throw(AssertionError(errors[:3])) if errors else None)
        b.close()
    s.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    out = os.path.join(ROOT, "docs", "browser_test_results.json")
    json.dump({"browser": "Chromium (Playwright headless)", "run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "passed": sum(r["result"] == "PASS" for r in results), "failed": sum(r["result"] == "FAIL" for r in results), "tests": results}, open(out, "w"), indent=1)
    print(f"\n{sum(r['result']=='PASS' for r in results)} passed, {sum(r['result']=='FAIL' for r in results)} failed")
    return 0 if all(r["result"] == "PASS" for r in results) else 1

if __name__ == "__main__": sys.exit(main())
