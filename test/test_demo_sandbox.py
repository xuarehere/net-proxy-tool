"""Tests for the isolated zero-login public demo sandbox mode."""

import http.client
import json
import os
import threading
import unittest
from pathlib import Path

from web import demo_sandbox
from web import server as console


class DemoSandboxUnitTests(unittest.TestCase):
    def test_demo_allowed_host(self):
        self.assertTrue(demo_sandbox.demo_allowed_host("localhost"))
        self.assertTrue(demo_sandbox.demo_allowed_host("xuarehere-net-proxy-tool.hf.space"))
        self.assertTrue(demo_sandbox.demo_allowed_host("net-proxy-tool.onrender.com"))
        self.assertFalse(demo_sandbox.demo_allowed_host("evil.example.com"))

    def test_ssrf_guard_blocks_private_and_loopback(self):
        self.assertTrue(demo_sandbox.is_safe_demo_probe_url("https://example.com/"))
        self.assertFalse(demo_sandbox.is_safe_demo_probe_url("http://127.0.0.1:8899/api/config"))
        self.assertFalse(demo_sandbox.is_safe_demo_probe_url("http://169.254.169.254/latest/meta-data/"))
        self.assertFalse(demo_sandbox.is_safe_demo_probe_url("http://10.0.0.1/"))
        self.assertFalse(demo_sandbox.is_safe_demo_probe_url("http://localhost:8080/"))

    def test_demo_server_end_to_end_without_token(self):
        old_env = dict(os.environ)
        old_demo = console.DEMO_MODE
        old_access = dict(console.ACCESS)
        try:
            os.environ.pop("NET_PROXY_ACCESS_TOKEN", None)
            console.DEMO_MODE = True
            console.ACCESS.update(token="", required=False, printed=False)
            demo_sandbox.init_demo_environment(console.start_local_gateway)
            httpd = console.ThreadingHTTPServer(("127.0.0.1", 0), console.ProxyConsoleHandler)
            port = httpd.server_port
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/config", headers={"Host": "xuarehere-net-proxy-tool.hf.space"})
                res = conn.getresponse()
                body = json.loads(res.read().decode("utf-8"))
                self.assertEqual(res.status, 200)
                self.assertTrue(body["demo_mode"])
                self.assertGreaterEqual(len(body["clients"]), 2)

                payload = json.dumps({"node_id": "node-edge-gpu-01", "action": "on", "node_revision": 1, "gateway_id": "gw-edge-hub"})
                conn.request("POST", "/api/node-switch", body=payload,
                             headers={"Host": "xuarehere-net-proxy-tool.hf.space", "Content-Type": "application/json", "Content-Length": str(len(payload))})
                sw_res = conn.getresponse()
                sw_body = json.loads(sw_res.read().decode("utf-8"))
                self.assertEqual(sw_res.status, 200)
                self.assertTrue(sw_body["success"])
                self.assertEqual(sw_body["managed_state"], "enabled")

                bad_payload = json.dumps({"host": "127.0.0.1", "port": 8080, "protocol": "http", "target_url": "http://169.254.169.254/"})
                conn.request("POST", "/api/test-gateway", body=bad_payload,
                             headers={"Host": "127.0.0.1", "Content-Type": "application/json", "Content-Length": str(len(bad_payload))})
                bad_res = conn.getresponse()
                self.assertEqual(bad_res.status, 400)
                bad_res.read()
                conn.close()
            finally:
                httpd.shutdown()
                httpd.server_close()
                console.stop_local_gateway()
        finally:
            console.DEMO_MODE = old_demo
            console.ACCESS.update(old_access)
            os.environ.clear()
            os.environ.update(old_env)


if __name__ == "__main__":
    unittest.main()
