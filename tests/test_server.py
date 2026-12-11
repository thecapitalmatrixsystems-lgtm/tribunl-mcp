"""Unit and protocol tests for the Tribunl MCP server.

Unit tests use mocked HTTP only, no live network, and mirror the
SDK test style (tests/test_tribunl.py in the SDK staging). The
stdio smoke test spawns the real server as a subprocess speaking
JSON-RPC over stdio, against a local mock bridge HTTP server, so
no live verdict is ever submitted and no trial is consumed.

Run from the staging directory:
    .venv/bin/python -m unittest discover -s tests -v
"""

import importlib.util
import json
import os
import select
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

STAGING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STAGING))

from tribunl_mcp.server import evaluate, status, verify  # noqa: E402

import tribunl  # noqa: E402

BRIDGE_VALIDATION = Path(
    "~/workspace/goals/clockwork-evaluator/hidden_files/a2a-bridge/"
    "step4/bundle_validation.py").expanduser()

EVALUATOR = "0x" + "11" * 20
QUOTE = "0x" + "ab" * 32
CHECKOUT = "https://checkout.stripe.com/c/pay/cs_test_abc"


def load_bridge_validation():
    spec = importlib.util.spec_from_file_location(
        "bridge_bundle_validation", BRIDGE_VALIDATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_bundle(bridge):
    """A bundle whose evidenceHash and leaf come from the bridge's
    own functions, so the cross-check is independent of tribunl."""
    bundle = {
        "jobId": 7,
        "verdict": "complete",
        "evaluator": EVALUATOR,
        "judgedAt": "2026-12-06T08:00:00Z",
        "rubricVersion": "0.2",
        "jobType": "research",
        "wouldBeFeeUsd": 2.00,
        "attestationQuoteHash": QUOTE,
        "checks": [
            {"id": "claims-cited", "result": "pass", "detail": "ok"},
            {"id": "sources-live", "result": "pass", "detail": "ok"},
            {"id": "numbers-recomputed", "result": "pass",
             "detail": "ok"},
            {"id": "dates-figures-match", "result": "pass",
             "detail": "ok"},
            {"id": "contradictions-flagged", "result": "pass",
             "detail": "ok"},
        ],
    }
    bundle["evidenceHash"] = "0x" + bridge.keccak256(
        bridge.canonical(bundle)).hex()
    leaf = "0x" + bridge.leaf_for_bundle(bundle).hex()
    return bundle, leaf


def completed_task(bundle, leaf, task_id="task-1"):
    return {
        "id": task_id,
        "status": {"state": "completed"},
        "artifacts": [
            {"name": "tribunl-verdict-text",
             "parts": [{"text": "Verdict: Complete. All five rubric "
                                "checks passed. Receipt: "
                                "https://thetribunl.com/feed Leaf: "
                                + leaf}]},
            {"name": "tribunl-verdict-data",
             "parts": [{"data": {
                 "verdict": bundle["verdict"],
                 "reasonHash": "0x" + "cd" * 32,
                 "leaf": leaf,
                 "evidenceBundle": bundle,
                 "attestationQuoteHash": QUOTE,
                 "rubricVersion": "0.2",
                 "receiptUrl": "https://thetribunl.com/feed",
             }}]},
        ],
    }


def auth_message(state, text):
    return {"id": "task-1",
            "status": {"state": state,
                       "message": {"parts": [{"text": text}]}},
            "artifacts": []}


class FakeResponse:
    """Minimal urlopen response: context manager with read()."""

    def __init__(self, payload):
        if isinstance(payload, (dict, list)):
            self._raw = json.dumps(payload).encode()
        elif isinstance(payload, str):
            self._raw = payload.encode()
        else:
            self._raw = payload
        self.status = 200

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ToolTestCase(unittest.TestCase):
    def setUp(self):
        self.bridge = load_bridge_validation()
        self.bundle, self.leaf = fixture_bundle(self.bridge)
        self.sleep_patch = patch("tribunl.time.sleep", lambda s: None)
        self.sleep_patch.start()
        self.addCleanup(self.sleep_patch.stop)
        self.env_patch = patch.dict(
            "os.environ", {"TRIBUNL_API_KEY": "test-key-123"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def mock_urlopen(self, responses):
        """Patch tribunl.urlopen with a queue of FakeResponses (or
        exceptions to raise). Returns the mock."""
        calls = {"n": 0}

        def fake(request, timeout=None):
            item = responses[min(calls["n"], len(responses) - 1)]
            calls["n"] += 1
            if isinstance(item, Exception):
                raise item
            return item

        patcher = patch("tribunl.urlopen", side_effect=fake)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def request_of(self, mock, index=0):
        return mock.call_args_list[index][0][0]

    def body_of(self, mock, index=0):
        return json.loads(self.request_of(mock, index).data.decode())


class EvaluateTests(ToolTestCase):
    def test_evaluate_complete(self):
        mock = self.mock_urlopen([
            FakeResponse({"jsonrpc": "2.0", "id": "a",
                          "result": {"task": {"id": "task-1"}}}),
            FakeResponse({"id": "task-1",
                          "status": {"state": "working"}}),
            FakeResponse(completed_task(self.bundle, self.leaf)),
        ])
        result = evaluate("Check this.", "The deliverable.",
                          sources=[{"id": "S1",
                                    "url": "https://example.com"}])
        self.assertEqual(result["status"], "verdict")
        self.assertEqual(result["verdict"], "complete")
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(result["job_id"], 7)
        self.assertEqual(result["leaf"], self.leaf)
        self.assertIn("Verdict: Complete", result["summary"])
        self.assertEqual(result["rubric_version"], "0.2")
        self.assertEqual(result["receipt_url"],
                         "https://thetribunl.com/feed")
        self.assertEqual(len(result["checks"]), 5)
        self.assertEqual(
            [c["id"] for c in result["checks"]],
            ["claims-cited", "sources-live", "numbers-recomputed",
             "dates-figures-match", "contradictions-flagged"])
        self.assertEqual(result["evidence_bundle"], self.bundle)
        # Submit used POST / with the auth headers and rubric.
        request = self.request_of(mock, 0)
        self.assertEqual(request.full_url,
                         "https://a2a.thetribunl.com/")
        self.assertEqual(request.get_header("X-api-key"),
                         "test-key-123")
        data = self.body_of(mock, 0)["params"]["message"]["parts"][1]["data"]
        self.assertEqual(data["jobType"], "research")

    def test_evaluate_reject_is_a_returned_verdict(self):
        bundle = dict(self.bundle)
        bundle["verdict"] = "reject"
        bundle["checks"] = [
            dict(c, result="fail" if c["id"] == "claims-cited"
                 else "pass") for c in self.bundle["checks"]]
        bundle["evidenceHash"] = "0x" + self.bridge.keccak256(
            self.bridge.canonical(
                {k: v for k, v in bundle.items()
                 if k != "evidenceHash"})).hex()
        leaf = "0x" + self.bridge.leaf_for_bundle(bundle).hex()
        self.mock_urlopen([
            FakeResponse({"jsonrpc": "2.0", "id": "a",
                          "result": {"task": {"id": "task-1"}}}),
            FakeResponse(completed_task(bundle, leaf)),
        ])
        result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "verdict")
        self.assertEqual(result["verdict"], "reject")
        self.assertEqual(result["leaf"], leaf)
        failed = [c for c in result["checks"]
                  if c["result"] == "fail"]
        self.assertEqual([c["id"] for c in failed], ["claims-cited"])

    def test_evaluate_retail_and_b2b_rubrics(self):
        for rubric in ("retail", "b2b"):
            mock = self.mock_urlopen([
                FakeResponse({"jsonrpc": "2.0", "id": "a",
                              "result": {"task": {"id": "task-1"}}}),
                FakeResponse(completed_task(self.bundle, self.leaf)),
            ])
            result = evaluate("B.", "D.", rubric=rubric)
            self.assertEqual(result["status"], "verdict")
            data = self.body_of(mock, 0)["params"]["message"]["parts"][1]["data"]
            self.assertEqual(data["jobType"], rubric)

    def test_evaluate_bad_rubric_is_an_error(self):
        mock = self.mock_urlopen([])
        result = evaluate("B.", "D.", rubric="audit")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("rubric", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_brief_over_cap(self):
        mock = self.mock_urlopen([])
        result = evaluate("x" * 8001, "D.")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("brief", result["message"])
        self.assertIn("8000", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_too_many_sources(self):
        mock = self.mock_urlopen([])
        sources = [{"id": f"S{i}", "text": "t"} for i in range(21)]
        result = evaluate("B.", "D.", sources=sources)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("sources", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_auth_required_returns_payment(self):
        self.mock_urlopen([
            FakeResponse({"jsonrpc": "2.0", "id": "a",
                          "result": {"task": {"id": "task-1"}}}),
            FakeResponse(auth_message(
                "auth-required",
                "Payment is needed before this job can be judged. "
                "This verdict costs $2.00. Pay here: " + CHECKOUT +
                " Judging starts automatically once payment is "
                "confirmed. Your task id is task-1.")),
        ])
        result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "payment_required")
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(result["price"], "$2.00")
        self.assertEqual(result["checkout_url"], CHECKOUT)
        self.assertIn("task_id", result["message"])

    def test_evaluate_429_surfaces_as_rate_limited(self):
        from urllib.error import HTTPError
        mock = self.mock_urlopen([
            HTTPError("https://a2a.thetribunl.com/", 429,
                      "Too Many Requests", {}, None),
        ])
        result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "rate_limited")
        self.assertEqual(mock.call_count, 1)

    def test_evaluate_missing_key(self):
        mock = self.mock_urlopen([])
        with patch.dict("os.environ", {}, clear=True):
            result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "authentication")
        self.assertIn("TRIBUNL_API_KEY", result["message"])
        self.assertIn("thetribunl.com", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_task_id_resumes_polling(self):
        """task_id resumes the parked task; no new job is
        submitted."""
        mock = self.mock_urlopen([
            FakeResponse(completed_task(self.bundle, self.leaf)),
        ])
        result = evaluate("B.", "D.", task_id="task-1")
        self.assertEqual(result["status"], "verdict")
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(mock.call_count, 1)
        request = self.request_of(mock, 0)
        self.assertEqual(
            request.full_url,
            "https://a2a.thetribunl.com/tasks/task-1")

    def test_evaluate_failed_judging_is_an_error(self):
        self.mock_urlopen([
            FakeResponse({"jsonrpc": "2.0", "id": "a",
                          "result": {"task": {"id": "task-1"}}}),
            FakeResponse(auth_message(
                "failed",
                "Judging failed after 3 attempts against the live "
                "CVM; no verdict was produced. Last error: timeout. "
                "The $2.00 payment was refunded (refund re_1).")),
        ])
        result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "judging_failed")
        self.assertIn("Judging failed after 3 attempts",
                      result["message"])


class VerifyTests(ToolTestCase):
    def test_verify_true(self):
        with patch("tribunl.urlopen",
                   side_effect=Exception("no network")):
            result = verify(self.leaf, bundle=self.bundle)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["valid"])
        self.assertTrue(result["leaf_matches"])
        self.assertTrue(result["attestation_present"])
        self.assertEqual(result["leaf"], self.leaf)
        self.assertEqual(result["job_id"], 7)
        self.assertEqual(result["judged_at"], "2026-12-06T08:00:00Z")
        self.assertIsNone(result["feed_root_listed"])

    def test_verify_false_when_leaf_tampered(self):
        with patch("tribunl.urlopen",
                   side_effect=Exception("no network")):
            result = verify("0x" + "ff" * 32, bundle=self.bundle)
        self.assertEqual(result["status"], "verified")
        self.assertFalse(result["valid"])
        self.assertFalse(result["leaf_matches"])
        self.assertTrue(result["attestation_present"])

    def test_verify_without_bundle_is_an_error(self):
        result = verify(self.leaf)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "bundle_required")
        self.assertFalse(result["valid"])
        self.assertIn("bundle", result["message"])

    def test_verify_float_job_id_coerced_to_int(self):
        """Live regression (Dec 6): the bundle travels through a
        protobuf Struct, so jobId arrives as a float. verify() must
        coerce it to int before hashing, exactly like the SDK."""
        bundle = {
            "jobId": 9000000011.0,
            "verdict": "complete",
            "evidenceHash": "0x0540b97298c2ddacbc1aa919a5c590c414"
                            "5f83229263fc925276c5d43a3280cc",
            "evaluator": "0xEE06d152480b1D5A99047E803018F0B4B8ccd1d1",
            "judgedAt": "2026-12-06T13:54:38Z",
            "attestationQuoteHash": "0x" + "ab" * 32,
        }
        leaf = ("0x24439bb454272a8c8d845da265d8d5906e5a4c0d6a3c3a"
                "59ca48b8f8c1dba154")
        with patch("tribunl.urlopen",
                   side_effect=Exception("no network")):
            result = verify(leaf, bundle=bundle)
        self.assertTrue(result["valid"])
        self.assertEqual(result["job_id"], 9000000011)
        self.assertIsInstance(result["job_id"], int)


class StatusTests(ToolTestCase):
    def test_status_static_info_no_network(self):
        mock = self.mock_urlopen([])
        result = status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["bridge"],
                         "https://a2a.thetribunl.com")
        self.assertEqual(result["network"], "Base Sepolia testnet")
        self.assertEqual(result["pricing_usd"],
                         {"core": 2.00, "retail": 2.00, "b2b": 25.00})
        self.assertIn("5 free verdicts", result["trials"])
        self.assertIn("never B2B", result["trials"])
        self.assertTrue(result["api_key_configured"])
        self.assertTrue(result["testnet_preview"])
        self.assertEqual(mock.call_count, 0)

    def test_status_reports_key_missing(self):
        with patch.dict("os.environ", {}, clear=True):
            result = status()
        self.assertFalse(result["api_key_configured"])


class StdioSmokeTests(unittest.TestCase):
    """End-to-end MCP protocol test over stdio: spawn the real
    server as a subprocess, speak JSON-RPC, and call evaluate
    against a local mock bridge. No live network, no trial spent."""

    @classmethod
    def setUpClass(cls):
        cls.bridge = load_bridge_validation()
        cls.bundle, cls.leaf = fixture_bundle(cls.bridge)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload):
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                self.rfile.read(length)
                self._send({"jsonrpc": "2.0", "id": "x",
                            "result": {"task": {"id": "task-1"}}})

            def do_GET(self):
                if self.path == "/tasks/task-1":
                    self._send(completed_task(
                        StdioSmokeTests.bundle,
                        StdioSmokeTests.leaf))
                else:
                    self.send_response(404)
                    self.end_headers()

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _start_server(self):
        env = dict(os.environ)
        env["TRIBUNL_API_KEY"] = "test-key-123"
        env["TRIBUNL_API_URL"] = f"http://127.0.0.1:{self.port}"
        env["PYTHONPATH"] = str(STAGING)
        venv_python = STAGING / ".venv" / "bin" / "python"
        proc = subprocess.Popen(
            [str(venv_python), "-m", "tribunl_mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, env=env)

        def _cleanup():
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    stream.close()
                except Exception:
                    pass

        self.addCleanup(_cleanup)
        return proc

    def _send(self, proc, obj):
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()

    def _read(self, proc, timeout=30):
        ready, _, _ = select.select([proc.stdout], [], [], timeout)
        self.assertTrue(ready, "no response from MCP server")
        line = proc.stdout.readline()
        self.assertTrue(line.strip(), "empty response from MCP server")
        return json.loads(line)

    def test_stdio_initialize_list_and_call(self):
        proc = self._start_server()
        self._send(proc, {"jsonrpc": "2.0", "id": 1,
                          "method": "initialize",
                          "params": {"protocolVersion": "2025-06-18",
                                     "capabilities": {},
                                     "clientInfo": {"name": "smoke",
                                                    "version": "0.1"}}})
        init = self._read(proc)
        self.assertEqual(init["result"]["serverInfo"]["name"], "tribunl")
        self._send(proc, {"jsonrpc": "2.0",
                          "method": "notifications/initialized"})
        self._send(proc, {"jsonrpc": "2.0", "id": 2,
                          "method": "tools/list"})
        listed = self._read(proc)
        names = sorted(t["name"] for t in listed["result"]["tools"])
        self.assertEqual(names, ["evaluate", "status", "verify"])
        self._send(proc, {"jsonrpc": "2.0", "id": 3,
                          "method": "tools/call",
                          "params": {"name": "evaluate",
                                     "arguments": {
                                         "brief": "Check this.",
                                         "deliverable": "The work.",
                                         "sources": [{"id": "S1",
                                                      "url": "https://example.com"}]}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        text = called["result"]["content"][0]["text"]
        result = json.loads(text)
        self.assertEqual(result["status"], "verdict")
        self.assertEqual(result["verdict"], "complete")
        self.assertEqual(result["leaf"], self.leaf)
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(len(result["checks"]), 5)
        proc.stdin.close()
        proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.read(), "")


if __name__ == "__main__":
    unittest.main()
