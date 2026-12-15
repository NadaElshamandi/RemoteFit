import io
import json
import os
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from remotefit import cli, core, llm, rules, skills

ROOT = Path(__file__).resolve().parents[1]
PROFILE = skills.load_profile()


class Eligibility(unittest.TestCase):
    def check(self, text, verdict):
        self.assertEqual(rules.eligibility(text).verdict, verdict, text)

    def test_worldwide(self):
        self.check("This role is open to candidates anywhere in the world.", "yes")

    def test_us_only(self):
        self.check("Software Engineer (Remote - US). Must be authorized to work in the United States.", "no")

    def test_emea(self):
        self.check("Location: Remote, EMEA.", "yes")

    def test_europe_is_unclear(self):
        self.check("Remote (Europe).", "unclear")

    def test_negated_home_country(self):
        self.check("We are not hiring in Turkey or Egypt at this time. Remote, EMEA.", "no")

    def test_explicit_home_beats_restriction(self):
        self.check("Must reside in the EU or in Türkiye.", "yes")

    def test_company_hq_is_not_a_restriction(self):
        self.check("Our company is based in Berlin, Germany. Fully remote team.", "unclear")

    def test_us_word_inside_other_words(self):
        # 'us' in 'focus' / 'join us' must not trigger a US restriction
        self.check("Join us! Our focus is remote work from anywhere in the world.", "yes")

    def test_evidence_is_the_deciding_sentence(self):
        e = rules.eligibility("Great team. Remote - UK only. Apply now.")
        self.assertEqual(e.verdict, "no")
        self.assertEqual(e.evidence, "Remote - UK only.")


class TimeZone(unittest.TestCase):
    def test_overlap_math(self):
        self.assertEqual(rules.overlap(-5), 4)    # EST 9-17 vs Ankara 9-21
        self.assertEqual(rules.overlap(-8), 1)    # PST
        self.assertEqual(rules.overlap(1), 8)     # CET

    def test_pacific_hours_are_hard(self):
        tz = rules.timezone("You must work Pacific time (PST) business hours.")
        self.assertEqual(tz.verdict, "hard")

    def test_range_around_cet(self):
        self.assertEqual(rules.timezone("Remote within ±3 hours of CET.").verdict, "ok")
        self.assertEqual(rules.timezone("Remote within ±1 hours of GMT.").verdict, "hard")

    def test_explicit_overlap_requirement(self):
        self.assertEqual(rules.timezone("At least 4 hours overlap with EST.").verdict, "ok")
        self.assertEqual(rules.timezone("At least 6 hours overlap with EST.").verdict, "hard")

    def test_utc_offset(self):
        self.assertEqual(rules.timezone("Working hours: UTC+2 core time.").verdict, "ok")


class Seniority(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(rules.seniority("Senior Data Engineer\n6+ years").level, "senior")
        self.assertEqual(rules.seniority("Software Engineer\n3-5 years of experience").level, "mid")
        self.assertEqual(rules.seniority("Junior Developer\n1+ years").level, "junior")

    def test_enrollment(self):
        s = rules.seniority("Software Engineering Intern\nMust be currently enrolled in a bachelor's degree.")
        self.assertEqual(s.level, "intern")
        self.assertTrue(s.requires_enrollment)


class Skills(unittest.TestCase):
    def test_react_native_is_not_react(self):
        self.assertEqual(skills.skills_in("We use React Native and Expo."), ["expo", "react native"])

    def test_rest_of_team_is_not_rest_api(self):
        self.assertNotIn("rest api", skills.skills_in("Work with the rest of the team."))

    def test_java_is_not_javascript(self):
        self.assertEqual(skills.skills_in("JavaScript"), ["javascript"])

    def test_match_splits_have_and_missing(self):
        have, missing = skills.match("Python, FastAPI, LLMs, PostgreSQL", PROFILE)
        self.assertEqual(have, ["postgresql", "python"])
        self.assertEqual(missing, ["fastapi", "llm"])


class Scoring(unittest.TestCase):
    def test_ineligible_scores_zero(self):
        rep = core.check("Junior Python dev. Remote - US only.", PROFILE)
        self.assertEqual(rep.fit_score, 0)

    def test_good_fit_scores_high(self):
        rep = core.check("Junior Full-Stack Engineer\nRemote, EMEA. TypeScript, React Native, Python, "
                         "PostgreSQL, RAG.", PROFILE)
        self.assertEqual(rep.eligible, "yes")
        self.assertGreaterEqual(rep.fit_score, 80)

    def test_enrollment_note(self):
        rep = core.check("Software Engineering Intern\nOpen to applicants based in Egypt. "
                         "Must be currently enrolled in a degree.", PROFILE)
        self.assertTrue(any("January 2027" in t for t in rep.tailor))


class LLMGuard(unittest.TestCase):
    LISTING = "Backend Engineer. Remote - US only. Python."

    def test_accepts_real_quote(self):
        d = llm.parse('{"eligible":"no","evidence":"Remote - US only.","seniority":"unspecified"}', self.LISTING)
        self.assertEqual(d["eligible"], "no")

    def test_rejects_invented_evidence(self):
        with self.assertRaises(llm.LLMError):
            llm.parse('{"eligible":"yes","evidence":"Open to candidates in Türkiye."}', self.LISTING)

    def test_rejects_verdict_without_evidence(self):
        with self.assertRaises(llm.LLMError):
            llm.parse('{"eligible":"no","evidence":""}', self.LISTING)

    def test_reads_json_inside_prose(self):
        d = llm.parse('Sure!\n```json\n{"eligible":"unclear","evidence":""}\n```', self.LISTING)
        self.assertEqual(d["eligible"], "unclear")


class _Stub(BaseHTTPRequestHandler):
    reply = ""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["temperature"] == 0 and self.headers["Authorization"] == "Bearer test-key"
        out = json.dumps({"choices": [{"message": {"content": _Stub.reply}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class LLMHttp(unittest.TestCase):
    """Runs the real HTTP path against a local stub of an OpenAI-compatible server."""

    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = {"REMOTEFIT_LLM_BASE_URL": f"http://127.0.0.1:{cls.server.server_port}/v1",
                   "REMOTEFIT_LLM_API_KEY": "test-key", "REMOTEFIT_LLM_MODEL": "stub"}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_cli_uses_llm_answer(self):
        listing = ROOT / "data" / "examples" / "emea_junior_fullstack.txt"
        _Stub.reply = json.dumps({"eligible": "yes", "seniority": "junior",
                                  "evidence": "This role is open to candidates across EMEA."})
        buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env), redirect_stdout(buf):
            cli.main(["check", str(listing), "--llm", "--json"])
        out = json.loads(buf.getvalue())
        self.assertEqual((out["source"], out["eligible"]), ("llm", "yes"))

    def test_cli_falls_back_when_llm_invents_evidence(self):
        listing = ROOT / "data" / "examples" / "us_only_backend.txt"
        _Stub.reply = json.dumps({"eligible": "yes", "evidence": "We hire in Türkiye."})
        buf, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env), redirect_stdout(buf), \
                mock.patch("sys.stderr", err):
            cli.main(["check", str(listing), "--llm", "--json"])
        out = json.loads(buf.getvalue())
        self.assertEqual((out["source"], out["eligible"]), ("rules", "no"))
        self.assertIn("rejected", err.getvalue())


class CliAndHtml(unittest.TestCase):
    def test_html_to_text_drops_scripts(self):
        t = cli.html_to_text("<html><script>var x=1</script><h1>Dev</h1><p>Remote, EMEA.</p></html>")
        self.assertEqual(t, "Dev\nRemote, EMEA.")

    def test_text_report_runs(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(["check", str(ROOT / "data" / "examples" / "emea_junior_fullstack.txt")])
        self.assertEqual(code, 0)
        self.assertIn("Eligible from Türkiye/Egypt: YES", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
