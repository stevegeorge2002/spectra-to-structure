import http.client
import json
from threading import Thread
import unittest

from src.reference_app import ReferenceAppServer


class ReferenceAppTests(unittest.TestCase):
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
            conn.request(method, path, None if body is None else json.dumps(body),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, response.getheader("Content-Type"), response.read()
        finally:
            conn.close()

    def test_static_frontend_and_demo_search(self):
        status, mime, page = self.request("GET", "/")
        self.assertEqual((status, mime), (200, "text/html; charset=utf-8"))
        self.assertIn(b"Spectra to Structure", page)
        status, _, data = self.request("GET", "/api/demo")
        self.assertEqual(status, 200)
        demo = json.loads(data)
        self.assertTrue(demo["example"])
        status, _, data = self.request("POST", "/api/search", {"query": demo["query"]})
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertTrue(result["example"])
        self.assertEqual(result["library_size"], len(demo["library"]))
        self.assertGreaterEqual(result["mass_window_matches"], 1)
        self.assertTrue(result["candidates"][0]["smiles"])

    def test_custom_library_and_no_mass_match(self):
        query = {"precursor_mz": 111, "peaks": [[31, 1], [47, 10]]}
        library = [{"id": "control", "name": "Control", "smiles": "CCO",
                    "precursor_mz": 111, "peaks": query["peaks"]}]
        status, _, data = self.request("POST", "/api/search", {"query": query, "library": library})
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertFalse(result["example"])
        self.assertEqual(result["candidates"][0]["id"], "control")
        query["precursor_mz"] = 150
        status, _, data = self.request("POST", "/api/search", {"query": query, "library": library})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["candidates"], [])

    def test_rerank_prompt_uses_deterministic_search_candidates(self):
        status, _, data = self.request("GET", "/api/demo")
        self.assertEqual(status, 200)
        demo = json.loads(data)

        status, _, data = self.request(
            "POST",
            "/api/rerank-prompt",
            {"query": demo["query"], "use_demo_library": True},
        )
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertGreater(result["candidate_count"], 0)
        self.assertIn("Observed spectrum", result["prompt"])
        self.assertIn("Retrieved candidates", result["prompt"])
        self.assertNotIn("{{", result["prompt"])

        status, _, data = self.request(
            "POST",
            "/api/rerank-prompt",
            {"query": {"precursor_mz": 1, "peaks": [[1, 1]]}},
        )
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(data))

    def test_validation_and_unrecognized_route(self):
        status, _, data = self.request("POST", "/api/search", {"query": []})
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(data))
        status, _, data = self.request("GET", "/api/no-such-route")
        self.assertEqual(status, 404)
        self.assertIn("error", json.loads(data))
