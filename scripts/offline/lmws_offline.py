"""Loopback-only boundary for controlled Python application-test processes.

This is instrumentation, not an OS firewall. The known native curl transport is
also checked; its automatic redirects and custom resolution are disabled only
in this opt-in test mode. Normal production imports install nothing.
"""
import builtins
import functools
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from urllib.parse import urljoin, urlsplit

CODE = "LMWS_EXTERNAL_NETWORK_BLOCKED"
MESSAGE = CODE + ": offline application tests allow loopback traffic only."
_installed = False
_patching_import = False
_patched_classes = set()


class OfflineNetworkError(PermissionError):
    """A destination was rejected before the underlying network operation."""


def is_loopback(host):
    if isinstance(host, bytes):
        try:
            host = host.decode("ascii", "strict")
        except UnicodeDecodeError:
            return False
    if not isinstance(host, str):
        return False
    host = host.strip().strip("[]").rstrip(".").lower()
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback or bool(getattr(address, "ipv4_mapped", None)
            and address.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def check_host(host):
    if not is_loopback(host):
        raise OfflineNetworkError(MESSAGE)


def check_url(url, base_url=None):
    if isinstance(url, bytes):
        url = url.decode("utf-8", "strict")
    parsed = urlsplit(urljoin(str(base_url or ""), str(url)))
    if parsed.scheme not in {"http", "https", "ws", "wss"}:
        raise OfflineNetworkError(MESSAGE)
    check_host(parsed.hostname)


def guard_socket_method(method):
    @functools.wraps(method)
    def call(connection, address, *args, **kwargs):
        if connection.family in {socket.AF_INET, socket.AF_INET6}:
            check_host(address[0] if isinstance(address, tuple) and address else None)
        return method(connection, address, *args, **kwargs)
    return call


def guard_lookup(method):
    @functools.wraps(method)
    def call(host, *args, **kwargs):
        check_host(host)
        return method(host, *args, **kwargs)
    return call


def child_environment(environment=None):
    """Keep the opt-in boundary even when a test supplies a small child env."""
    result = dict(os.environ if environment is None else environment)
    guard = str(Path(__file__).resolve().parent)
    paths = result.get("PYTHONPATH", "").split(os.pathsep)
    if guard not in paths:
        result["PYTHONPATH"] = os.pathsep.join([guard, *filter(None, paths)])
    option = "--require=" + json.dumps(str(Path(guard) / "node.cjs").replace("\\", "/"))
    options = result.get("NODE_OPTIONS", "")
    if option not in options:
        result["NODE_OPTIONS"] = option + (" " + options if options else "")
    result["LMWS_TEST_OFFLINE"] = "1"
    return result


def _patch_native_http():
    """Patch native HTTP only when already imported; keep child startup light."""
    global _patching_import
    if _patching_import:
        return
    _patching_import = True
    try:
        session_module = sys.modules.get("curl_cffi.requests.session")
        if session_module is not None:
            for name in ("Session", "AsyncSession"):
                cls = getattr(session_module, name, None)
                if cls is None or cls in _patched_classes:
                    continue
                original = cls.request
                if name == "AsyncSession":
                    def make_async(original_method):
                        @functools.wraps(original_method)
                        async def request(self, method, url, *args, **kwargs):
                            check_url(url, getattr(self, "base_url", None))
                            kwargs["allow_redirects"] = False
                            return await original_method(self, method, url, *args, **kwargs)
                        return request
                    cls.request = make_async(original)
                else:
                    def make_sync(original_method):
                        @functools.wraps(original_method)
                        def request(self, method, url, *args, **kwargs):
                            check_url(url, getattr(self, "base_url", None))
                            kwargs["allow_redirects"] = False
                            return original_method(self, method, url, *args, **kwargs)
                        return request
                    cls.request = make_sync(original)
                _patched_classes.add(cls)
        curl_module = sys.modules.get("curl_cffi.curl")
        const_module = sys.modules.get("curl_cffi.const")
        cls = getattr(curl_module, "Curl", None)
        options = getattr(const_module, "CurlOpt", None)
        if cls is not None and options is not None and cls not in _patched_classes:
            original_setopt, original_perform, original_reset = cls.setopt, cls.perform, cls.reset

            @functools.wraps(original_setopt)
            def setopt(self, option, value):
                if option == options.URL:
                    check_url(value)
                    self._lmws_checked_url = True
                elif option == options.FOLLOWLOCATION and value:
                    raise OfflineNetworkError(MESSAGE)
                elif option in {options.CONNECT_TO, options.RESOLVE} and value:
                    raise OfflineNetworkError(MESSAGE)
                elif option == options.PROXY and value:
                    proxy = value.decode() if isinstance(value, bytes) else str(value)
                    check_url(proxy if "://" in proxy else "http://" + proxy)
                return original_setopt(self, option, value)

            @functools.wraps(original_perform)
            def perform(self, *args, **kwargs):
                if not getattr(self, "_lmws_checked_url", False):
                    raise OfflineNetworkError(MESSAGE)
                return original_perform(self, *args, **kwargs)

            @functools.wraps(original_reset)
            def reset(self, *args, **kwargs):
                self._lmws_checked_url = False
                return original_reset(self, *args, **kwargs)

            cls.setopt, cls.perform, cls.reset = setopt, perform, reset
            _patched_classes.add(cls)
    finally:
        _patching_import = False


def install():
    """Install exactly once, only on an explicit application-test invocation."""
    global _installed
    if _installed or os.environ.get("LMWS_TEST_OFFLINE") != "1":
        return False
    _installed = True
    for name in ("connect", "connect_ex"):
        setattr(socket.socket, name, guard_socket_method(getattr(socket.socket, name)))
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        setattr(socket, name, guard_lookup(getattr(socket, name)))
    original_getnameinfo = socket.getnameinfo

    @functools.wraps(original_getnameinfo)
    def getnameinfo(address, *args, **kwargs):
        check_host(address[0] if isinstance(address, tuple) and address else None)
        return original_getnameinfo(address, *args, **kwargs)
    socket.getnameinfo = getnameinfo
    original_popen = subprocess.Popen

    class OfflinePopen(original_popen):
        def __init__(self, *args, **kwargs):
            positional = list(args)
            environment = positional[10] if len(positional) > 10 else kwargs.get("env")
            environment = child_environment(environment)
            if len(positional) > 10:
                positional[10] = environment
            else:
                kwargs["env"] = environment
            command = positional[0] if positional else kwargs.get("args")
            if isinstance(command, (tuple, list)) and command:
                if Path(str(command[0])).name.lower().startswith("python") and any(
                        flag in command[1:] for flag in ("-I", "-S")):
                    raise OfflineNetworkError(MESSAGE)
            super().__init__(*positional, **kwargs)
    subprocess.Popen = OfflinePopen
    original_import = builtins.__import__

    @functools.wraps(original_import)
    def guarded_import(*args, **kwargs):
        module = original_import(*args, **kwargs)
        _patch_native_http()
        return module
    builtins.__import__ = guarded_import
    _patch_native_http()
    return True
