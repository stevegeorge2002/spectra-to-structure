import http.client
import io
import json
import socket
from threading import Thread
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from src.model_provider import MAX_RESPONSE_BYTES, ModelProvider, ModelProviderError
from src.reference_app import ReferenceAppServer


def completion_response(content):
    return io.BytesIO(json.dumps({
        "choices": [{"message": {"content": content}}],
    }).encode("utf-8"))


class ModelProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = ModelProvider({
            "SPECTRA_LLM_BASE_URL": "https://model.example/v1",
            "SPECTRA_LLM_MODEL": "test-model",
            "SPECTRA_LLM_API_KEY": "test-secret",
        })
        self.provider._opener = Mock()

    def request(self, content):
        self.provider._opener.open.return_value = completion_response(content)
        return self.provider.rerank("evidence prompt", ["candidate-a", "candidate-b"])

    def test_valid_ranking_is_parsed_and_key_not_exposed_in_status(self):
        result = self.request(json.dumps({
            "ranking": [
                {"id": "candidate-b", "score": 0.8, "reason": "Explains the intense fragments."},
                {"id": "candidate-a", "score": 0.4, "reason": "Weaker fragment agreement."},
            ],
        }))

        self.assertEqual([item["id"] for item in result], ["candidate-b", "candidate-a"])
        self.assertEqual(result[0]["score"], 0.8)
        self.assertEqual(self.provider.status(), {"enabled": True, "model": "test-model"})
        self.assertNotIn("test-secret", json.dumps(self.provider.status()))
        request = self.provider._opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")
        self.assertEqual(self.provider._opener.open.call_args.kwargs["timeout"], 10)

    def test_bad_json_and_invalid_rankings_are_rejected(self):
        invalid_contents = [
            "not JSON",
            '{"ranking":[{"id":"candidate-a","score":NaN,"reason":"bad"}]}',
            '{"ranking": [{"id":"candidate-a","score":0.5,"reason":"ok"}]}',
            json.dumps({"ranking": [
                {"id": "candidate-a", "score": 0.5, "reason": "ok"},
                {"id": "not-allowed", "score": 0.4, "reason": "unknown"},
            ]}),
            json.dumps({"ranking": [
                {"id": "candidate-a", "score": 0.5, "reason": "ok"},
                {"id": "candidate-a", "score": 0.4, "reason": "duplicate"},
            ]}),
            json.dumps({"ranking": [
                {"id": "candidate-a", "score": 1.1, "reason": "out of range"},
                {"id": "candidate-b", "score": 0.4, "reason": "ok"},
            ]}),
            json.dumps({"ranking": [
                {"id": "candidate-a", "score": 0.5, "reason": "ok"},
                {"id": "candidate-b", "score": 0.4, "reason": 2},
            ]}),
        ]
        for content in invalid_contents:
            with self.subTest(content=content), self.assertRaises(ModelProviderError) as raised:
                self.request(content)
            self.assertEqual(str(raised.exception), "Model provider returned an invalid ranking.")
            self.assertNotIn("test-secret", str(raised.exception))

    def test_network_timeout_and_http_errors_are_safe(self):
        self.provider._opener.open.side_effect = socket.timeout("test-secret")
        with self.assertRaises(ModelProviderError) as raised:
            self.provider.rerank("prompt", ["candidate-a"])
        self.assertEqual(raised.exception.status, 504)
        self.assertEqual(str(raised.exception), "Model provider request timed out.")
        self.assertNotIn("test-secret", str(raised.exception))

        self.provider._opener.open.side_effect = OSError("test-secret")
        with self.assertRaises(ModelProviderError) as raised:
            self.provider.rerank("prompt", ["candidate-a"])
        self.assertEqual(str(raised.exception), "Model provider could not be reached.")
        self.assertNotIn("test-secret", str(raised.exception))

        self.provider._opener.open.side_effect = HTTPError(
            "https://test-secret", 500, "test-secret", {}, None,
        )
        with self.assertRaises(ModelProviderError) as raised:
            self.provider.rerank("prompt", ["candidate-a"])
        self.assertEqual(str(raised.exception), "Model provider returned an unsuccessful response.")
        self.assertNotIn("test-secret", str(raised.exception))

    def test_oversized_provider_response_is_rejected(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b"x" * (MAX_RESPONSE_BYTES + 1)
        self.provider._opener.open.return_value = response
        with self.assertRaises(ModelProviderError) as raised:
            self.provider.rerank("prompt", ["candidate-a"])
        self.assertEqual(str(raised.exception), "Model provider response was too large.")

    def test_unconfigured_and_unsafe_urls_are_disabled_or_rejected(self):
        disabled = ModelProvider(environ={})
        self.assertEqual(disabled.status(), {"enabled": False, "model": None})
        with self.assertRaises(ModelProviderError):
            disabled.rerank("prompt", ["candidate-a"])

        for url in (
            "http://model.example/v1",
            "https://user:password@model.example/v1",
            "ftp://model.example/v1",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                ModelProvider({
                    "SPECTRA_LLM_BASE_URL": url,
                    "SPECTRA_LLM_MODEL": "test-model",
                    "SPECTRA_LLM_API_KEY": "test-secret",
                })


class ModelProviderRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ReferenceAppServer(("127.0.0.1", 0))
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(
                method,
                path,
                None if body is None else json.dumps(body),
                {"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_status_and_consent_gate(self):
        self.server.model_provider = ModelProvider({
            "SPECTRA_LLM_BASE_URL": "https://model.example/v1",
            "SPECTRA_LLM_MODEL": "test-model",
            "SPECTRA_LLM_API_KEY": "test-secret",
        })
        self.server.model_provider._opener = Mock()
        status, result = self.request("GET", "/api/model/status")
        self.assertEqual(status, 200)
        self.assertEqual(result, {"enabled": True, "model": "test-model"})
        self.assertNotIn("test-secret", json.dumps(result))

        status, result = self.request("POST", "/api/model/rerank", {"query": {}})
        self.assertEqual(status, 403)
        self.assertIn("consent_to_model", result["error"])
        self.server.model_provider._opener.open.assert_not_called()

    def test_model_route_reruns_search_then_sends_prompt_only_after_consent(self):
        provider = Mock()
        provider.enabled = True
        provider.rerank.side_effect = lambda prompt, ids: [
            {"id": identity, "score": 0.7, "reason": "Evidence supports this candidate."}
            for identity in ids
        ]
        self.server.model_provider = provider
        query = self.server.demo_query
        payload = {"query": query, "use_demo_library": True, "consent_to_model": True}

        status, result = self.request("POST", "/api/model/rerank", payload)

        self.assertEqual(status, 200)
        self.assertGreater(result["candidate_count"], 0)
        prompt, ids = provider.rerank.call_args.args
        self.assertIn("Observed spectrum", prompt)
        self.assertEqual([item["id"] for item in result["ranking"]], ids)
        provider.rerank.assert_called_once()

    def test_unconfigured_route_does_not_call_model(self):
        self.server.model_provider = ModelProvider(environ={})
        status, result = self.request(
            "POST",
            "/api/model/rerank",
            {"query": self.server.demo_query, "use_demo_library": True, "consent_to_model": True},
        )
        self.assertEqual(status, 503)
        self.assertEqual(result, {"error": "Model reranking is not configured."})
        self.assertNotIn("test-secret", json.dumps(result))

    def test_provider_failure_is_sanitized_in_route_response(self):
        provider = ModelProvider({
            "SPECTRA_LLM_BASE_URL": "https://model.example/v1",
            "SPECTRA_LLM_MODEL": "test-model",
            "SPECTRA_LLM_API_KEY": "test-secret",
        })
        provider._opener = Mock()
        provider._opener.open.side_effect = OSError("test-secret")
        self.server.model_provider = provider
        status, result = self.request(
            "POST",
            "/api/model/rerank",
            {
                "query": self.server.demo_query,
                "use_demo_library": True,
                "consent_to_model": True,
            },
        )
        self.assertEqual(status, 502)
        self.assertEqual(result, {"error": "Model provider could not be reached."})
        self.assertNotIn("test-secret", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
