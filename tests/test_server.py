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
# tribunl-mcp 0.1.11 requires tribunl>=0.1.9 (Rubric
# Marketplace checklist tools plus precedent search and the
# declaration-aware TVF v0.1 reference verifier).
# Until that SDK is published and
# installed, run
# against the sibling SDK source when it is present, so the
# tests exercise the exact pairing that will ship.
SDK_STAGING = Path(__file__).resolve().parents[2] / "tribunl"
if (SDK_STAGING / "tribunl.py").exists():
    sys.path.insert(0, str(SDK_STAGING))

from tribunl_mcp.server import check_pack, evaluate, list_rubrics, precedent_search, publish_rubric, reputation, status, verify, verify_verdict  # noqa: E402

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
                                    "url": "https://example.com"}],
                          job_value_usd=100)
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
        self.assertEqual(data["jobValueUsd"], 100)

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
        result = evaluate("B.", "D.", job_value_usd=100)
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
            result = evaluate("B.", "D.", rubric=rubric,
                              job_value_usd=100)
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
        result = evaluate("x" * 8001, "D.", job_value_usd=100)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("brief", result["message"])
        self.assertIn("8000", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_too_many_sources(self):
        mock = self.mock_urlopen([])
        sources = [{"id": f"S{i}", "text": "t"} for i in range(21)]
        result = evaluate("B.", "D.", sources=sources,
                          job_value_usd=100)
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
        result = evaluate("B.", "D.", job_value_usd=100)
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
        result = evaluate("B.", "D.", job_value_usd=100)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "rate_limited")
        self.assertEqual(mock.call_count, 1)

    def test_evaluate_missing_key(self):
        mock = self.mock_urlopen([])
        with patch.dict("os.environ", {}, clear=True):
            result = evaluate("B.", "D.", job_value_usd=100)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "authentication")
        self.assertIn("TRIBUNL_API_KEY", result["message"])
        self.assertIn("thetribunl.com", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_job_value_required(self):
        mock = self.mock_urlopen([])
        result = evaluate("B.", "D.")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("job_value_usd is required", result["message"])
        self.assertIn("minimum $25", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_job_value_required_for_b2b(self):
        mock = self.mock_urlopen([])
        result = evaluate("B.", "D.", rubric="b2b")
        self.assertEqual(result["error"], "input_required")
        self.assertIn("job_value_usd is required", result["message"])
        self.assertNotIn("minimum $25", result["message"])
        self.assertEqual(mock.call_count, 0)

    def test_evaluate_job_value_below_floor(self):
        mock = self.mock_urlopen([])
        result = evaluate("B.", "D.", rubric="retail",
                          job_value_usd=24.99)
        self.assertEqual(result["error"], "input_required")
        self.assertIn("below the $25 minimum", result["message"])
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
        result = evaluate("B.", "D.", job_value_usd=100)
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



MAINNET_ROOT = "0x" + "aa" * 32
SEPOLIA_ROOT = "0x" + "bb" * 32
ZERO_ROOT = "0x" + "00" * 32


class FakeRpc:
    """tribunl.urlopen stand-in routing registry RPC by URL."""

    def __init__(self, mainnet_root=ZERO_ROOT,
                 sepolia_root=ZERO_ROOT, mainnet_error=False):
        self.roots = {tribunl.DEFAULT_MAINNET_RPC_URL: mainnet_root,
                      tribunl.DEFAULT_SEPOLIA_RPC_URL: sepolia_root}
        self.chains = {tribunl.DEFAULT_MAINNET_RPC_URL: 8453,
                       tribunl.DEFAULT_SEPOLIA_RPC_URL: 84532}
        self.mainnet_error = mainnet_error
        self.calls = []

    def __call__(self, request, timeout=None):
        url = request.full_url
        if url not in self.roots:
            raise Exception("no feed in fake rpc")
        body = json.loads(request.data.decode())
        self.calls.append((url, body))
        if self.mainnet_error and url == tribunl.DEFAULT_MAINNET_RPC_URL:
            raise Exception("rpc down")
        if body["method"] == "eth_chainId":
            return FakeResponse(
                {"jsonrpc": "2.0", "id": 1,
                 "result": hex(self.chains[url])})
        return FakeResponse(
            {"jsonrpc": "2.0", "id": 1, "result": self.roots[url]})

    def urls(self):
        return [url for url, _ in self.calls]


class RegistryVerifyTests(ToolTestCase):
    def bundle_on(self, judged_at):
        bundle = dict(self.bundle, judgedAt=judged_at)
        leaf = "0x" + tribunl.leaf_for_bundle(bundle).hex()
        return bundle, leaf

    def test_versions_are_the_staged_pairing(self):
        import tribunl_mcp
        self.assertEqual(tribunl.__version__, "0.1.9")
        self.assertEqual(tribunl_mcp.__version__, "0.1.11")

    def test_verify_post_cutover_mainnet_first(self):
        bundle, leaf = self.bundle_on("2026-12-14T08:00:00Z")
        rpc = FakeRpc(mainnet_root=MAINNET_ROOT,
                      sepolia_root=SEPOLIA_ROOT)
        with patch("tribunl.urlopen", side_effect=rpc):
            result = verify(leaf, bundle=bundle)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["valid"])
        self.assertEqual(result["registry_root"], MAINNET_ROOT)
        self.assertEqual(result["registry_source"], "mainnet")
        self.assertEqual(result["registry_chain_id"], 8453)
        self.assertTrue(result["registry_authoritative"])
        self.assertNotIn(tribunl.DEFAULT_SEPOLIA_RPC_URL, rpc.urls())

    def test_verify_pre_cutover_sepolia_fallback(self):
        rpc = FakeRpc(mainnet_root=ZERO_ROOT,
                      sepolia_root=SEPOLIA_ROOT)
        with patch("tribunl.urlopen", side_effect=rpc):
            result = verify(self.leaf, bundle=self.bundle)
        self.assertTrue(result["valid"])
        self.assertEqual(result["registry_root"], SEPOLIA_ROOT)
        self.assertEqual(result["registry_source"], "sepolia")
        self.assertEqual(result["registry_chain_id"], 84532)
        self.assertTrue(result["registry_authoritative"])
        self.assertEqual(rpc.urls()[0],
                         tribunl.DEFAULT_MAINNET_RPC_URL)

    def test_verify_bad_env_registry_refused(self):
        rpc = FakeRpc()
        with patch.dict("os.environ",
                        {"TRIBUNL_MAINNET_REGISTRY": "0x1234"}):
            with patch("tribunl.urlopen", side_effect=rpc):
                result = verify(self.leaf, bundle=self.bundle)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "registry_config")
        self.assertFalse(result["valid"])
        self.assertIn("refusing to guess", result["message"])
        self.assertEqual(rpc.calls, [])

    def test_verify_check_registry_false(self):
        rpc = FakeRpc(mainnet_root=MAINNET_ROOT)
        with patch("tribunl.urlopen", side_effect=rpc):
            result = verify(self.leaf, bundle=self.bundle,
                            check_registry=False)
        self.assertTrue(result["valid"])
        self.assertIsNone(result["registry_root"])
        self.assertEqual(rpc.calls, [])


class ReputationTests(ToolTestCase):
    RECORD = {
        "agentId": "estate:vault:007",
        "alias": "vault-007",
        "name": "Vault 007, Liquidation Keeper",
        "status": "active",
        "verdicts": {"individual": {"judged": 5, "complete": 3,
                                     "reject": 2,
                                     "completeRate": 0.6},
                      "grouped": {"epochs": 18, "complete": 17,
                                   "reject": 1}},
        "proofCouncil": {"reviewed": 14, "pass": 9, "flag": 5,
                          "passRate": 0.6429},
        "badge": {"profileUrl":
                  "https://thetribunl.com/reputation/vault-007/"},
        "history": [{"epoch": "2026-12-13", "verdict": "complete"}],
    }

    def test_reputation_summary_keyless(self):
        mock = self.mock_urlopen([FakeResponse(self.RECORD)])
        with patch.dict("os.environ", {}, clear=True):
            result = reputation("vault-007")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["agent_status"], "active")
        self.assertEqual(result["agentId"], "estate:vault:007")
        self.assertEqual(
            result["verdicts"]["individual"],
            {"judged": 5, "complete": 3, "reject": 2,
             "completeRate": 0.6})
        self.assertEqual(result["proofCouncil"]["pass"], 9)
        self.assertEqual(result["proofCouncil"]["flag"], 5)
        self.assertNotIn("history", result)
        self.assertEqual(result["history_epochs"], 1)
        self.assertEqual(
            result["full_history_url"],
            "https://a2a.thetribunl.com/reputation/vault-007"
            "?history=full")
        request = self.request_of(mock)
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.get_header("X-api-key"))

    def test_reputation_canonical_id(self):
        mock = self.mock_urlopen([FakeResponse(self.RECORD)])
        result = reputation("estate:vault:007")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(self.request_of(mock).full_url.endswith(
            "/reputation/estate%3Avault%3A007"))

    def test_reputation_unknown_agent(self):
        import io
        from urllib.error import HTTPError
        body = json.dumps({
            "error": "unknown_agent",
            "message": "No public reputation profile for "
                       "'vault-999'. List public profiles at "
                       "/reputation."}).encode()
        err = HTTPError(
            "https://a2a.thetribunl.com/reputation/vault-999",
            404, "Not Found", {}, io.BytesIO(body))
        self.mock_urlopen([err])
        result = reputation("vault-999")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "unknown_agent")

    def test_reputation_empty_id_no_network(self):
        mock = self.mock_urlopen([])
        result = reputation("  ")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)


class PrecedentTests(ToolTestCase):
    RESULT = {
        "denominator": {"searched": 528, "matched": 14,
                        "complete": 9, "reject": 5},
        "results": [
            {"jobId": 2026121401, "agentId": "estate:vault:001",
             "outcome": "reject", "rubric": "core",
             "epoch": "2026-12-14",
             "citation": "Tribunl verdict 2026121401, "
                         "estate:vault:001, reject, rubric core "
                         "0.2, epoch 2026-12-14"},
        ],
    }

    def test_precedent_search_keyless(self):
        mock = self.mock_urlopen([FakeResponse(self.RESULT)])
        with patch.dict("os.environ", {}, clear=True):
            result = precedent_search(rubric="core",
                                      check="claims-cited",
                                      outcome="reject", limit=10)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["denominator"]["matched"], 14)
        self.assertEqual(result["denominator"]["complete"], 9)
        self.assertEqual(result["denominator"]["reject"], 5)
        self.assertEqual(result["results"][0]["outcome"], "reject")
        request = self.request_of(mock)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(
            request.full_url,
            "https://a2a.thetribunl.com/precedent"
            "?rubric=core&check=claims-cited"
            "&outcome=reject&limit=10")
        self.assertIsNone(request.get_header("X-api-key"))

    def test_precedent_search_all_filters(self):
        mock = self.mock_urlopen([FakeResponse(self.RESULT)])
        result = precedent_search(
            q="citation missing", agent="vault-007",
            date_from="2026-12-01", date_to="2026-12-14",
            offset=20)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(
            self.request_of(mock).full_url,
            "https://a2a.thetribunl.com/precedent"
            "?q=citation+missing&agent=vault-007"
            "&from=2026-12-01&to=2026-12-14&offset=20")

    def test_precedent_search_bad_input_no_network(self):
        mock = self.mock_urlopen([])
        for kwargs in ({"outcome": "pass"}, {"limit": 0},
                       {"limit": 101}, {"offset": -1}):
            result = precedent_search(**kwargs)
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)

    def test_precedent_search_rate_limited(self):
        import io
        from urllib.error import HTTPError
        body = json.dumps({
            "error": "rate_limited",
            "message": "rate limited"}).encode()
        err = HTTPError(
            "https://a2a.thetribunl.com/precedent",
            429, "Too Many Requests", {}, io.BytesIO(body))
        self.mock_urlopen([err])
        result = precedent_search(outcome="reject")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "rate_limited")



class RubricMarketplaceTests(ToolTestCase):
    LIST = {"rubrics": [
        {"id": "acme/research-citations@1.0.0", "author": "acme",
         "slug": "research-citations", "latestVersion": "1.0.0",
         "title": "Research citations", "purpose": "Cited work",
         "category": "research", "priceTier": "free",
         "house": False,
         "stats": {"verdicts": 3, "complete": 2, "reject": 1,
                   "appeals": 0, "lastJudgedAt": None}}],
        "count": 1}
    BODY = {"slug": "research-citations", "version": "1.0.0",
            "title": "Research citations",
            "purpose": "Every claim is cited.",
            "checks": [{"id": "claims-cited",
                        "description": "Claims carry citations",
                        "evidence": "Source list",
                        "rule": "Pass when every claim cites"}],
            "outcomeRule": "Complete when every check passes."}

    def test_list_rubrics_keyless(self):
        mock = self.mock_urlopen([FakeResponse(self.LIST)])
        with patch.dict("os.environ", {}, clear=True):
            result = list_rubrics(q="citations", author="acme")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["count"], 1)
        self.assertFalse(result["rubrics"][0]["house"])
        request = self.request_of(mock)
        self.assertEqual(
            request.full_url,
            "https://a2a.thetribunl.com/rubrics"
            "?q=citations&author=acme")
        self.assertIsNone(request.get_header("X-api-key"))

    def test_publish_rubric_with_key(self):
        mock = self.mock_urlopen([FakeResponse(
            {"id": "acme/research-citations@1.0.0",
             "author": "acme", "slug": "research-citations",
             "version": "1.0.0", "contentHash": "sha256:abc",
             "priceTier": "free", "house": False})])
        result = publish_rubric(dict(self.BODY))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["priceTier"], "free")
        self.assertFalse(result["house"])
        request = self.request_of(mock)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url,
                         "https://a2a.thetribunl.com/rubrics")
        self.assertEqual(request.get_header("X-api-key"),
                         "test-key-123")
        self.assertEqual(self.body_of(mock)["slug"],
                         "research-citations")

    def test_publish_rubric_bad_body_no_network(self):
        mock = self.mock_urlopen([])
        result = publish_rubric({"slug": "x"})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)

    def test_publish_rubric_missing_key(self):
        mock = self.mock_urlopen([])
        with patch.dict("os.environ", {}, clear=True):
            result = publish_rubric(dict(self.BODY))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "authentication")
        self.assertEqual(mock.call_count, 0)

    def test_publish_rubric_price_tier(self):
        mock = self.mock_urlopen([FakeResponse(
            {"id": "acme/research-citations@1.0.0",
             "priceTier": "premium", "house": False})])
        result = publish_rubric(
            dict(self.BODY, priceTier="premium"))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["priceTier"], "premium")
        self.assertEqual(self.body_of(mock)["priceTier"],
                         "premium")

    def test_publish_rubric_bad_tier_no_network(self):
        mock = self.mock_urlopen([])
        result = publish_rubric(
            dict(self.BODY, priceTier="gold"))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)

    def test_status_pricing_tiers(self):
        result = status()
        pricing = result["pricing_usd"]
        self.assertEqual(
            pricing["marketplace_rubric_verdict_standard"], 2.50)
        self.assertEqual(
            pricing["marketplace_rubric_verdict_premium"], 3.00)
        self.assertEqual(
            pricing["marketplace_rubric_verdict_b2b"], 30.00)
        self.assertEqual(
            pricing["checklist_author_share_standard"], 0.35)
        self.assertIn("70% of the checklist fee",
                      result["rubric_marketplace"])

    def test_evaluate_marketplace_rubric(self):
        mock = self.mock_urlopen([
            FakeResponse({"jsonrpc": "2.0", "id": "a",
                          "result": {"task": {"id": "task-1"}}}),
            FakeResponse(completed_task(self.bundle, self.leaf)),
        ])
        result = evaluate(
            "B.", "D.", rubric="acme/research-citations@1.0.0",
            job_value_usd=100)
        self.assertEqual(result["status"], "verdict")
        data = self.body_of(mock, 0)["params"]["message"]["parts"][1]["data"]
        self.assertEqual(data["rubric"],
                         "acme/research-citations@1.0.0")
        self.assertEqual(data["jobType"], "research")

    def test_evaluate_marketplace_rubric_job_floor(self):
        mock = self.mock_urlopen([])
        result = evaluate(
            "B.", "D.", rubric="acme/research-citations@1.0.0",
            job_value_usd=10)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)


class CheckPackTests(ToolTestCase):
    RESULT = {
        "pack_id": "9f2c", "pack": "sql-data-mutation",
        "passed": True,
        "checks": [
            {"name": "read_only", "status": "pass",
             "detail": "SELECT", "evidence": {}},
            {"name": "pii_scan", "status": "skipped",
             "detail": "no sample rows", "evidence": {}},
        ],
        "request_hash": "aa", "receipt_hash": "bb",
        "price_cents": 2,
        "billing": {"funding": "x402", "price_cents": 2},
    }

    def test_check_pack_keyless_x402(self):
        mock = self.mock_urlopen([FakeResponse(self.RESULT)])
        with patch.dict("os.environ", {}, clear=True):
            result = check_pack(
                {"pack": "sql-data-mutation",
                 "sql": "SELECT region FROM orders LIMIT 100"},
                payment_header="signed-x402")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["passed"])
        self.assertEqual(
            [c["status"] for c in result["checks"]],
            ["pass", "skipped"])
        request = self.request_of(mock)
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(
            request.full_url.endswith("/checks/pack"))
        self.assertIsNone(request.get_header("X-api-key"))
        self.assertEqual(request.get_header("Payment-signature"),
                         "signed-x402")

    def test_check_pack_prepaid_key(self):
        mock = self.mock_urlopen([FakeResponse(self.RESULT)])
        result = check_pack(
            {"pack": "api-webhook-payload",
             "payload": {"amount": 4200}})
        self.assertEqual(result["status"], "ok")
        self.assertIsNotNone(
            self.request_of(mock).get_header("X-api-key"))

    def test_check_pack_bad_pack_no_network(self):
        mock = self.mock_urlopen([])
        result = check_pack({"pack": "nope", "payload": {}})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "input_required")
        self.assertEqual(mock.call_count, 0)

    def test_check_pack_payment_required(self):
        import io
        from urllib.error import HTTPError
        challenge = {"message": "payment required",
                     "price_cents": 2}
        err = HTTPError(
            "https://a2a.thetribunl.com/checks/pack", 402,
            "Payment Required", {},
            io.BytesIO(json.dumps(challenge).encode()))
        self.mock_urlopen([err])
        with patch.dict("os.environ", {}, clear=True):
            result = check_pack(
                {"pack": "sql-data-mutation",
                 "sql": "SELECT 1 LIMIT 1"})
        self.assertEqual(result["status"], "payment_required")
        self.assertEqual(result["price_cents"], 2)


class StatusTests(ToolTestCase):
    def test_status_static_info_no_network(self):
        mock = self.mock_urlopen([])
        result = status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["bridge"],
                         "https://a2a.thetribunl.com")
        self.assertIn("Base mainnet (chain 8453)",
                      result["network"])
        self.assertIn("20261214", result["network"])
        self.assertEqual(
            result["verdict_registry"],
            {"mainnet": {"chain_id": 8453,
                         "address": tribunl.VERDICT_REGISTRY_MAINNET},
             "sepolia": {"chain_id": 84532,
                         "address": tribunl.VERDICT_REGISTRY_SEPOLIA},
             "cutover_epoch": 20261214})
        self.assertEqual(result["tools"], 14)
        self.assertEqual(result["pricing_usd"],
                         {"core": 2.00, "retail": 2.00, "b2b": 25.00,
                          "guard_check": 0.02, "spend_check": 0.02,
                          "assertion": 0.01, "fast_verdict": 0.25,
                          "check_pack": 0.02, "reputation": 0.00,
                          "precedent_search": 0.00,
                          "list_rubrics": 0.00,
                          "publish_rubric": 0.00,
                          "marketplace_rubric_verdict_free": 2.00,
                          "marketplace_rubric_verdict_standard": 2.50,
                          "marketplace_rubric_verdict_premium": 3.00,
                          "marketplace_rubric_verdict_b2b": 30.00,
                          "checklist_author_share_standard": 0.35,
                          "checklist_author_share_premium": 0.70,
                          "checklist_author_share_b2b": 3.50})
        self.assertIn("checklist", result["rubric_marketplace"])
        self.assertIn("70% of the checklist fee",
                      result["rubric_marketplace"])
        self.assertIn("not endorsement", result["rubric_marketplace"])
        self.assertIn("free case-law search", result["precedent"])
        self.assertIn("no API key required", result["precedent"])
        self.assertIn("api-webhook-payload", result["check_pack"])
        self.assertIn("sql-data-mutation", result["check_pack"])
        self.assertIn("5 free verdicts", result["trials"])
        self.assertIn("after a card is saved", result["trials"])
        self.assertIn("never B2B", result["trials"])
        self.assertIn("trials remain testnet", result["trials"])
        self.assertIn("100 free each", result["trials"])
        self.assertIn("Stripe live mode", result["network"])
        self.assertIn("x402 on Base mainnet", result["network"])
        self.assertNotIn("Stripe test mode", result["network"])
        self.assertTrue(result["api_key_configured"])
        self.assertFalse(result["testnet_preview"])
        self.assertEqual(mock.call_count, 0)

    def test_status_reports_key_missing(self):
        with patch.dict("os.environ", {}, clear=True):
            result = status()
        self.assertFalse(result["api_key_configured"])


class VerifyVerdictToolTests(ToolTestCase):
    def tvf(self):
        verdict = {
            "tvfVersion": "0.1",
            "verdictId": "erc8004:8453:1236752:42",
            "jobId": 42,
            "issuer": {"id": "erc8004:8453:1236752",
                       "address": EVALUATOR},
            "subject": {"id": "estate:vault:007",
                        "granularity": "individual"},
            "outcome": "complete",
            "rubric": {"id": "research", "version": "0.2"},
            "checks": [{"id": "claims-cited", "result": "pass",
                        "detail": "ok"}],
            "judgedAt": "2026-12-15T12:00:00Z",
            "hashAlg": "keccak256",
            "hashProfile": "tvf-0.1",
            "attestation": {"type": "none",
                            "quoteHash": "0x" + "00" * 32},
        }
        verdict["evidenceHash"] = tribunl.evidence_hash(verdict)
        return verdict

    def test_verify_verdict_l1_offline(self):
        result = verify_verdict(self.tvf())
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["valid"])
        self.assertEqual(result["conformance"]["issuer_level"],
                         "L1")
        self.assertEqual(result["steps"]["trust"]["status"],
                         "skipped")

    def test_verify_verdict_trust_separate(self):
        result = verify_verdict(self.tvf(), trust_list=["other"])
        self.assertTrue(result["valid"])
        self.assertFalse(result["trust"]["trusted"])

    def test_verify_verdict_tamper_fails(self):
        verdict = self.tvf()
        verdict["checks"][0]["detail"] = "changed"
        result = verify_verdict(verdict)
        self.assertFalse(result["valid"])
        self.assertEqual(result["steps"]["evidence_hash"]["status"],
                         "fail")

    def test_verify_verdict_legacy_bundle(self):
        result = verify_verdict(self.bundle)
        self.assertTrue(result["valid"])
        self.assertEqual(result["format"], "legacy-bundle")

    # Declaration-aware trust (0.1.9). Keys 1 and 2 are public
    # test keys, never real issuer keys.
    SIGNER = "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf"

    def signed_tvf(self, judged_at="2026-12-20T12:00:00Z"):
        verdict = self.tvf()
        verdict["judgedAt"] = judged_at
        verdict["issuer"] = {"id": "erc8004:8453:1236752",
                             "address": self.SIGNER}
        verdict["rubric"]["contentHash"] = "0x" + "11" * 32
        verdict["deliverableHash"] = "0x" + "cd" * 32
        verdict["evidenceHash"] = tribunl.evidence_hash(verdict)
        return tribunl.sign_verdict(verdict, 1)

    def declaration(self):
        record = {
            "recordType": "tvf-key-declaration",
            "tvfVersion": "0.1",
            "issuerId": "erc8004:8453:1236752",
            "signer": self.SIGNER,
            "alg": "secp256k1-eip712",
            "chainId": 8453,
            "effectiveFrom": "2026-12-16T00:00:00Z",
            "custody": {"type": "cvm-derived",
                        "keyPath": "/tribunl/tvf-signing/v1"},
            "status": "active",
            "signatures": [],
        }
        record = tribunl.sign_key_record(
            record, 1, role="issuer-signer")
        return tribunl.sign_key_record(
            record, 2, role="founder-countersigner")

    def trust_document(self):
        return {"tvfVersion": "0.1",
                "publisher": {"id": "erc8004:8453:1236752"},
                "updatedAt": "2026-12-16T00:00:00Z",
                "criteria": "Listed issuers issue TVF verdicts.",
                "issuers": [{
                    "issuerId": "erc8004:8453:1236752",
                    "level": "L3-attested",
                    "since": "2026-12-15",
                    "status": "listed",
                    "signer": self.SIGNER,
                    "signingSince": "2026-12-16T00:00:00Z",
                    "keyDeclaration":
                        "https://thetribunl.com/standard/"
                        "key-declaration.json"}]}

    def test_verify_verdict_declaration_trusted(self):
        result = verify_verdict(
            self.signed_tvf(), trust_list=self.trust_document(),
            key_records=[self.declaration()])
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["valid"], result)
        self.assertTrue(result["trust"]["trusted"])
        self.assertEqual(
            result["trust"]["declaration"]["status"], "declared")
        self.assertEqual(result["steps"]["trust"]["status"],
                         "pass")

    def test_verify_verdict_revoked_key_not_trusted(self):
        revocation = {
            "recordType": "tvf-key-revocation",
            "tvfVersion": "0.1",
            "issuerId": "erc8004:8453:1236752",
            "signer": self.SIGNER,
            "alg": "secp256k1-eip712",
            "chainId": 8453,
            "effectiveAt": "2026-12-19T00:00:00Z",
            "reason": "suspected compromise",
            "signatures": [],
        }
        revocation = tribunl.sign_key_record(
            revocation, 2, role="founder-countersigner")
        result = verify_verdict(
            self.signed_tvf(), trust_list=self.trust_document(),
            key_records=[self.declaration(), revocation])
        self.assertTrue(result["valid"], result)
        self.assertFalse(result["trust"]["trusted"])
        self.assertEqual(
            result["trust"]["declaration"]["status"], "revoked")

    def test_verify_verdict_unsigned_after_signing_since(self):
        verdict = self.signed_tvf()
        del verdict["signature"]
        result = verify_verdict(
            verdict, trust_list=self.trust_document(),
            key_records=[self.declaration()])
        self.assertTrue(result["valid"], result)
        self.assertFalse(result["trust"]["trusted"])
        self.assertEqual(
            result["trust"]["declaration"]["status"],
            "unsigned_after_signing_since")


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
                if self.path == "/rubrics":
                    self._send({
                        "id": "acme/research-citations@1.0.0",
                        "author": "acme",
                        "slug": "research-citations",
                        "version": "1.0.0",
                        "contentHash": "sha256:abc",
                        "priceTier": "free", "house": False})
                elif self.path == "/checks/pack":
                    self._send({
                        "pack_id": "9f2c",
                        "pack": "sql-data-mutation",
                        "passed": True,
                        "checks": [{"name": "read_only",
                                    "status": "pass",
                                    "detail": "SELECT",
                                    "evidence": {}}],
                        "price_cents": 2,
                        "billing": {"funding": "prepaid",
                                    "price_cents": 2}})
                else:
                    self._send({"jsonrpc": "2.0", "id": "x",
                                "result": {"task": {"id": "task-1"}}})

            def do_GET(self):
                if self.path == "/reputation/vault-007":
                    self._send({
                        "agentId": "estate:vault:007",
                        "alias": "vault-007",
                        "verdicts": {"individual": {
                            "judged": 5, "complete": 3, "reject": 2,
                            "completeRate": 0.6}},
                        "proofCouncil": {"reviewed": 14, "pass": 9,
                                          "flag": 5,
                                          "passRate": 0.6429},
                        "history": [{"epoch": "2026-12-13"}],
                    })
                elif self.path.startswith("/precedent"):
                    self._send({
                        "denominator": {"searched": 528,
                                        "matched": 14,
                                        "complete": 9,
                                        "reject": 5},
                        "results": [{
                            "jobId": 2026121401,
                            "agentId": "estate:vault:001",
                            "outcome": "reject",
                            "rubric": "core",
                            "epoch": "2026-12-14",
                            "citation": "Tribunl verdict "
                                        "2026121401"}],
                    })
                elif self.path.startswith("/rubrics"):
                    self._send({"rubrics": [{
                        "id": "acme/research-citations@1.0.0",
                        "author": "acme",
                        "slug": "research-citations",
                        "latestVersion": "1.0.0",
                        "title": "Research citations",
                        "purpose": "Cited work",
                        "category": "research",
                        "priceTier": "free", "house": False,
                        "stats": {"verdicts": 3, "complete": 2,
                                  "reject": 1, "appeals": 0,
                                  "lastJudgedAt": None}}],
                        "count": 1})
                elif self.path == "/tasks/task-1":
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
        pythonpath = [str(STAGING)]
        if (SDK_STAGING / "tribunl.py").exists():
            pythonpath.insert(0, str(SDK_STAGING))
        env["PYTHONPATH"] = os.pathsep.join(pythonpath)
        venv_python = STAGING / ".venv" / "bin" / "python"
        python = str(venv_python) if venv_python.exists() \
            else sys.executable
        proc = subprocess.Popen(
            [python, "-m", "tribunl_mcp"],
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
        self.assertEqual(names, ["assertion", "check_balance", "check_pack", "evaluate", "fast_verdict", "guard_check", "list_rubrics", "precedent_search", "publish_rubric", "reputation", "spend_check", "status", "verify", "verify_verdict"])
        self.assertEqual(len(names), 14)
        self.assertFalse(any("sign" in name for name in names),
                         "no signing tool by design")
        # Every tool carries all four annotations, set truthfully:
        # read-only lookups repeat safely, paid tools are never
        # destructive, idempotent only where the bridge replays
        # (guard and spend require an idempotency_key; assertion,
        # fast verdict, and check pack replay only with a caller
        # supplied key, so they do not claim it), and status is
        # static local info, the one closed-world tool.
        read_only = {"readOnlyHint": True,
                     "destructiveHint": False,
                     "idempotentHint": True,
                     "openWorldHint": True}
        paid_idempotent = {"readOnlyHint": False,
                           "destructiveHint": False,
                           "idempotentHint": True,
                           "openWorldHint": True}
        paid = {"readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": False,
                "openWorldHint": True}
        expected_annotations = {
            "evaluate": paid,
            "guard_check": paid_idempotent,
            "spend_check": paid_idempotent,
            "assertion": paid,
            "fast_verdict": paid,
            "check_pack": paid,
            "check_balance": read_only,
            "reputation": read_only,
            "precedent_search": read_only,
            "list_rubrics": read_only,
            "publish_rubric": paid,
            "verify": read_only,
            "verify_verdict": read_only,
            "status": {**read_only, "openWorldHint": False},
        }
        for tool in listed["result"]["tools"]:
            self.assertEqual(
                tool.get("annotations"),
                expected_annotations[tool["name"]],
                f"annotations for {tool['name']}")
        verify_verdict_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "verify_verdict")
        self.assertIn(
            "key_records",
            verify_verdict_tool["inputSchema"]["properties"])
        self.assertIn("no signing tool",
                      verify_verdict_tool["description"])
        check_pack_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "check_pack")
        self.assertIn("before sending a webhook",
                      check_pack_tool["description"])
        self.assertIn("before running SQL",
                      check_pack_tool["description"])
        self.assertIn("$0.02", check_pack_tool["description"])
        evaluate_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "evaluate")
        self.assertIn(
            "job_value_usd",
            evaluate_tool["inputSchema"]["properties"])
        precedent_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "precedent_search")
        precedent_description = " ".join(
            precedent_tool["description"].lower().split())
        self.assertIn(
            "before paying for or delivering work, check how "
            "similar work was judged",
            precedent_description)
        self.assertIn("statute", precedent_description)
        self.assertIn("case law", precedent_description)
        for param in ("q", "rubric", "check", "outcome", "agent",
                      "date_from", "date_to", "limit", "offset"):
            self.assertIn(
                param,
                precedent_tool["inputSchema"]["properties"])
        list_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "list_rubrics")
        list_description = " ".join(
            list_tool["description"].lower().split())
        self.assertIn("checklist", list_description)
        self.assertIn("not endorsement", list_description)
        for param in ("q", "author", "category"):
            self.assertIn(
                param, list_tool["inputSchema"]["properties"])
        publish_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "publish_rubric")
        publish_description = " ".join(
            publish_tool["description"].lower().split())
        self.assertIn("publish your checklist",
                      publish_description)
        self.assertIn("earns 70% of the checklist fee",
                      publish_description)
        self.assertIn(
            "body", publish_tool["inputSchema"]["properties"])
        verify_tool = next(
            t for t in listed["result"]["tools"]
            if t["name"] == "verify")
        self.assertIn(
            "proof", verify_tool["inputSchema"]["properties"])
        self.assertIn(
            "check_registry",
            verify_tool["inputSchema"]["properties"])
        self._send(proc, {"jsonrpc": "2.0", "id": 3,
                          "method": "tools/call",
                          "params": {"name": "evaluate",
                                     "arguments": {
                                         "brief": "Check this.",
                                         "deliverable": "The work.",
                                         "sources": [{"id": "S1",
                                                      "url": "https://example.com"}],
                                         "job_value_usd": 100}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        text = called["result"]["content"][0]["text"]
        result = json.loads(text)
        self.assertEqual(result["status"], "verdict")
        self.assertEqual(result["verdict"], "complete")
        self.assertEqual(result["leaf"], self.leaf)
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(len(result["checks"]), 5)
        self._send(proc, {"jsonrpc": "2.0", "id": 4,
                          "method": "tools/call",
                          "params": {"name": "reputation",
                                     "arguments": {
                                         "agent_id": "vault-007"}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        result = json.loads(called["result"]["content"][0]["text"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(
            result["verdicts"]["individual"]["complete"], 3)
        self.assertEqual(result["proofCouncil"]["pass"], 9)
        self.assertNotIn("history", result)
        self.assertEqual(result["history_epochs"], 1)
        self._send(proc, {"jsonrpc": "2.0", "id": 5,
                          "method": "tools/call",
                          "params": {"name": "check_pack",
                                     "arguments": {
                                         "body": {
                                             "pack": "sql-data-mutation",
                                             "sql": "SELECT region FROM orders LIMIT 100"}}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        result = json.loads(called["result"]["content"][0]["text"])
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["passed"])
        self.assertEqual(result["checks"][0]["status"], "pass")
        self._send(proc, {"jsonrpc": "2.0", "id": 6,
                          "method": "tools/call",
                          "params": {"name": "precedent_search",
                                     "arguments": {
                                         "rubric": "core",
                                         "outcome": "reject",
                                         "limit": 5}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        result = json.loads(called["result"]["content"][0]["text"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["denominator"]["matched"], 14)
        self.assertEqual(result["denominator"]["reject"], 5)
        self.assertEqual(result["results"][0]["outcome"], "reject")
        self._send(proc, {"jsonrpc": "2.0", "id": 7,
                          "method": "tools/call",
                          "params": {"name": "list_rubrics",
                                     "arguments": {
                                         "author": "acme"}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        result = json.loads(called["result"]["content"][0]["text"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["rubrics"][0]["priceTier"], "free")
        self._send(proc, {"jsonrpc": "2.0", "id": 8,
                          "method": "tools/call",
                          "params": {"name": "publish_rubric",
                                     "arguments": {"body": {
                                         "slug": "research-citations",
                                         "version": "1.0.0",
                                         "title": "Research citations",
                                         "purpose": "Every claim is cited.",
                                         "checks": [{
                                             "id": "claims-cited",
                                             "description": "Claims carry citations",
                                             "evidence": "Source list",
                                             "rule": "Pass when every claim cites"}],
                                         "outcomeRule": "Complete when every check passes."}}}})
        called = self._read(proc)
        self.assertFalse(called["result"]["isError"])
        result = json.loads(called["result"]["content"][0]["text"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["id"],
                         "acme/research-citations@1.0.0")
        self.assertFalse(result["house"])
        proc.stdin.close()
        proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.read(), "")


if __name__ == "__main__":
    unittest.main()
