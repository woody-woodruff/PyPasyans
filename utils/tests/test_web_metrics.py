"""E8: ``GET /metrics`` -- Prometheus text exposition, localhost-only."""

import sys
import unittest
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

from pasyans.webserver import PairingStore, start_server


def _serve():
	store = PairingStore()
	store.open_session()
	srv = start_server(store, 0, "127.0.0.1")
	base = f"http://127.0.0.1:{srv.server_address[1]}"
	return srv, base, store


class MetricsTest(unittest.TestCase):
	httpd: Any
	store: Any
	base: str

	@classmethod
	def setUpClass(cls):
		cls.httpd, cls.base, cls.store = _serve()

	@classmethod
	def tearDownClass(cls):
		cls.httpd.shutdown()

	def _get(self, path):
		with urllib.request.urlopen(self.base + path, timeout=5) as r:
			return r.status, r.headers.get("Content-Type", ""), r.read().decode()

	def _value(self, body, name):
		for line in body.splitlines():
			if line.startswith(name + " "):
				return float(line.split()[1])
		self.fail(f"metric {name} missing")

	def test_prometheus_format(self):
		status, ctype, body = self._get("/metrics")
		self.assertEqual(status, 200)
		self.assertTrue(ctype.startswith("text/plain"))
		for name in (
			"pypasyans_up",
			"pypasyans_uptime_seconds",
			"pypasyans_session_open",
			"pypasyans_clients_approved",
			"pypasyans_clients_pending",
			"pypasyans_pair_requests_total",
			"pypasyans_clicks_total",
			"pypasyans_sse_connections",
			"pypasyans_blocked_ips",
		):
			self.assertIn(f"# TYPE {name} ", body, f"missing TYPE for {name}")
			self._value(body, name)  # parses => well-formed sample line

	def test_counters_move(self):
		_, _, before = self._get("/metrics")
		pairs_before = self._value(before, "pypasyans_pair_requests_total")
		client = self.store.pair("metric-phone", "10.0.0.9")
		self.store.approve(client.token)
		_, _, after = self._get("/metrics")
		self.assertEqual(self._value(after, "pypasyans_pair_requests_total"), pairs_before + 1)
		self.assertGreaterEqual(self._value(after, "pypasyans_clients_approved"), 1)
		self.assertEqual(self._value(after, "pypasyans_session_open"), 1)

	def test_scrape_burst_never_rate_limited(self):
		# /metrics sits in _rate_exempt alongside /health: frequent scrapes
		# must not trip the limiter that protects the board routes.
		for _ in range(40):
			status, _, _ = self._get("/metrics")
			self.assertEqual(status, 200)


if __name__ == "__main__":
	unittest.main()
