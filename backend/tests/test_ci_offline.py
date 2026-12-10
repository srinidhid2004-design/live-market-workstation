"""Offline boundary tests use fake network edges or reject before a real call."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

GUARD = Path(__file__).resolve().parents[2] / "scripts/offline"
sys.path.insert(0, str(GUARD))
import lmws_offline as guard


class OfflineBoundaryTests(unittest.TestCase):
    def child(self, code):
        environment = dict(os.environ, LMWS_TEST_OFFLINE="1")
        environment["PYTHONPATH"] = str(GUARD) + os.pathsep + environment.get("PYTHONPATH", "")
        result = subprocess.run([sys.executable, "-X", "utf8", "-B", "-c", code],
            env=environment, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, "Guarded child failed: " + result.stderr[-1000:])
        return result.stdout.strip()

    def test_loopback_hosts_and_urls_are_allowed(self):
        for host in ("127.0.0.1", "127.1.2.3", "localhost", "LOCALHOST.", "::1", "[::1]", "::ffff:127.0.0.1"):
            with self.subTest(host=host):
                self.assertTrue(guard.is_loopback(host))
                guard.check_host(host)
        for url in ("http://localhost:8000/api/health", "https://127.0.0.1/", "ws://[::1]:5173/socket"):
            guard.check_url(url)

    def test_external_and_unknown_destinations_fail_with_safe_diagnostic(self):
        for host in ("example.invalid", "8.8.8.8", "0.0.0.0", "::", None, b"\xff"):
            with self.subTest(host=host), self.assertRaisesRegex(guard.OfflineNetworkError, guard.CODE):
                guard.check_host(host)
        for url in ("https://example.invalid/private?token=never-print", "file:" + "/" * 3 + "local", "ftp://localhost/data"):
            with self.assertRaises(guard.OfflineNetworkError) as caught:
                guard.check_url(url)
            self.assertNotIn("never-print", str(caught.exception))

    def test_real_socket_wrapper_delegates_loopback_and_blocks_external_before_edge(self):
        calls = []
        wrapped = guard.guard_socket_method(lambda *args: calls.append(args) or "delegated")
        connection = SimpleNamespace(family=socket.AF_INET)
        self.assertEqual(wrapped(connection, ("127.0.0.1", 8000)), "delegated")
        with self.assertRaises(guard.OfflineNetworkError):
            wrapped(connection, ("example.invalid", 443))
        self.assertEqual(len(calls), 1)

    def test_real_dns_wrapper_rejects_before_resolver_and_allows_localhost(self):
        calls = []
        wrapped = guard.guard_lookup(lambda host: calls.append(host) or "local")
        self.assertEqual(wrapped("localhost"), "local")
        with self.assertRaises(guard.OfflineNetworkError):
            wrapped("example.invalid")
        self.assertEqual(calls, ["localhost"])

    def test_child_environment_reasserts_both_guards_and_preserves_options(self):
        result = guard.child_environment({"KEEP": "yes", "PYTHONPATH": "existing", "NODE_OPTIONS": "--trace-warnings"})
        paths = result["PYTHONPATH"].split(os.pathsep)
        self.assertEqual(result["KEEP"], "yes")
        self.assertEqual(result["LMWS_TEST_OFFLINE"], "1")
        self.assertIn(str(Path(guard.__file__).resolve().parent), paths)
        self.assertIn("existing", paths)
        self.assertIn("node.cjs", result["NODE_OPTIONS"])
        self.assertIn("--trace-warnings", result["NODE_OPTIONS"])

    def test_python_startup_blocks_external_dns_and_socket(self):
        result = self.child("""
import socket,lmws_offline
assert lmws_offline._installed
for operation in [lambda:socket.getaddrinfo('example.invalid',443),lambda:socket.create_connection(('example.invalid',443)),lambda:socket.getnameinfo(('8.8.8.8',443),0)]:
 try: operation()
 except lmws_offline.OfflineNetworkError: pass
 else: raise AssertionError('Boundary did not reject')
print('blocked-before-network')
""")
        self.assertEqual(result, "blocked-before-network")

    def test_custom_environment_python_descendant_keeps_boundary(self):
        snippet = "import socket,lmws_offline;assert lmws_offline._installed;\ntry:socket.getaddrinfo('example.invalid',443)\nexcept lmws_offline.OfflineNetworkError:print('descendant-blocked')\nelse:raise AssertionError('unguarded')"
        result = self.child("""
import os,subprocess,sys
code=""" + repr(snippet) + """
r=subprocess.run([sys.executable,'-B','-c',code],env={'SYSTEMROOT':os.environ.get('SYSTEMROOT','')},capture_output=True,text=True,timeout=10)
assert r.returncode==0,r.stderr
print(r.stdout.strip())
""")
        self.assertEqual(result, "descendant-blocked")

    def test_custom_environment_node_descendant_keeps_boundary(self):
        node = shutil.which("node.exe") or shutil.which("node")
        self.assertIsNotNone(node, "The locked Node runtime is required.")
        result = self.child("""
import os,subprocess
node=""" + repr(node) + """
code="try{require('node:dns').lookup('example.invalid',()=>{});throw Error('unguarded')}catch(e){if(e.code!=='LMWS_EXTERNAL_NETWORK_BLOCKED')throw e;console.log('node-descendant-blocked')}"
r=subprocess.run([node,'-e',code],env={'SYSTEMROOT':os.environ.get('SYSTEMROOT','')},capture_output=True,text=True,timeout=10)
assert r.returncode==0,r.stderr
print(r.stdout.strip())
""")
        self.assertEqual(result, "node-descendant-blocked")

    def test_inactive_flag_import_does_not_patch_normal_production_methods(self):
        spec = importlib.util.spec_from_file_location("inactive_offline_guard", GUARD / "lmws_offline.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        before = socket.socket.connect, socket.getaddrinfo, subprocess.Popen
        with patch.dict(os.environ, {"LMWS_TEST_OFFLINE": "0"}):
            self.assertFalse(module.install())
        self.assertEqual(before, (socket.socket.connect, socket.getaddrinfo, subprocess.Popen))

    def test_native_curl_url_redirect_and_resolution_guards(self):
        result = self.child("""
import curl_cffi,lmws_offline
from curl_cffi.const import CurlOpt
assert curl_cffi.Curl in lmws_offline._patched_classes
c=curl_cffi.Curl()
try:
 for option,value in [(CurlOpt.URL,'https://example.invalid/'),(CurlOpt.FOLLOWLOCATION,1),(CurlOpt.PROXY,'http://example.invalid:8080'),(CurlOpt.RESOLVE,['localhost:80:8.8.8.8'])]:
  try:c.setopt(option,value)
  except lmws_offline.OfflineNetworkError:pass
  else:raise AssertionError('Native option not rejected')
 c.setopt(CurlOpt.URL,'http://127.0.0.1:8000/')
 print('native-curl-config-guarded')
finally:c.close()
""")
        self.assertEqual(result, "native-curl-config-guarded")

    def test_lazy_native_http_wrapper_uses_fake_edge_and_disables_redirects(self):
        calls = []
        class Session:
            base_url = None
            def request(self, method, url, **kwargs):
                calls.append((method, url, kwargs))
                return "local-response"
        class AsyncSession:
            base_url = None
            async def request(self, method, url, **kwargs):
                calls.append((method, url, kwargs))
                return "local-async-response"
        fake = SimpleNamespace(Session=Session, AsyncSession=AsyncSession)
        with patch.dict(sys.modules, {"curl_cffi.requests.session": fake}):
            guard._patch_native_http()
            self.assertEqual(Session().request(method="GET", url="http://localhost/"), "local-response")
            with self.assertRaises(guard.OfflineNetworkError):
                Session().request("GET", "https://example.invalid/")
            coroutine = AsyncSession().request("GET", "http://127.0.0.1/")
            with self.assertRaises(StopIteration) as ended:
                coroutine.send(None)
            self.assertEqual(ended.exception.value, "local-async-response")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(row[2]["allow_redirects"] is False for row in calls))

    def test_python_isolation_flags_cannot_drop_startup_guard(self):
        self.assertEqual(self.child("""
import subprocess,sys,lmws_offline
for flag in ['-I','-S']:
 try:subprocess.run([sys.executable,flag,'-c','pass'])
 except lmws_offline.OfflineNetworkError:pass
 else:raise AssertionError('Startup guard could be bypassed')
print('guard-retained')
"""), "guard-retained")
