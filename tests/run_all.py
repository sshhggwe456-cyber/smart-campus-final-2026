"""Runs API tests (always) and browser tests (if playwright is installed); writes docs/*_results files."""
import json, os, sys, time, unittest, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
class R(unittest.TextTestResult):
    rows = []
    def addSuccess(self, t): super().addSuccess(t); self.rows.append((t, "PASS", ""))
    def addFailure(self, t, e): super().addFailure(t, e); self.rows.append((t, "FAIL", self._exc_info_to_string(e, t)[-400:]))
    def addError(self, t, e): super().addError(t, e); self.rows.append((t, "ERROR", self._exc_info_to_string(e, t)[-400:]))
def main():
    import tests.test_api as ta
    suite = unittest.defaultTestLoader.loadTestsFromModule(ta)
    t0 = time.time(); res = unittest.TextTestRunner(resultclass=R, verbosity=1).run(suite)
    tests = [{"id": t.id().split(".")[-1], "doc": (t._testMethodDoc or ""), "result": r, "detail": d} for t, r, d in R.rows]
    out = {"suite": "API/integration (unittest, real HTTP server, temp SQLite DB)", "run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - t0, 1),
           "total": res.testsRun, "passed": sum(x["result"] == "PASS" for x in tests), "failed": len(res.failures) + len(res.errors), "tests": tests}
    json.dump(out, open(os.path.join(ROOT, "docs", "api_test_results.json"), "w"), indent=1)
    code = 0 if out["failed"] == 0 else 1
    try:
        import playwright  # noqa
        code |= subprocess.call([sys.executable, os.path.join(ROOT, "tests", "test_browser.py")])
    except ImportError:
        print("Playwright not installed: browser tests skipped (pip install playwright && playwright install chromium)")
    return code
if __name__ == "__main__": sys.exit(main())
