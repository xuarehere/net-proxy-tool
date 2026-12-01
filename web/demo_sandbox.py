"""Isolated zero-login sandbox helpers for public net-proxy-tool live demos.

Uses only the Python standard library and keeps all configuration in an
ephemeral temporary directory while safely simulating remote SSH/Docker nodes.
"""

import ipaddress
import json
import os
import tempfile
import time
import urllib.parse
from pathlib import Path

from sdk.config import DEFAULT_TEST_URL, NO_PROXY, save_config


_PUBLIC_DEMO_HOST_SUFFIXES = (
    ".hf.space",
    ".huggingface.co",
    ".onrender.com",
    ".koyeb.app",
    ".railway.app",
)


def is_demo_mode(explicit=None):
    """Return True when --demo or NET_PROXY_DEMO is enabled."""
    if explicit is not None:
        return bool(explicit)
    return os.environ.get("NET_PROXY_DEMO", "").strip().lower() in ("1", "true", "yes")


def demo_allowed_host(hostname):
    """Allow local loopback and standard public PaaS hostnames in demo mode."""
    if not hostname:
        return False
    host = hostname.strip().lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    configured = os.environ.get("NET_PROXY_PUBLIC_HOST", "").strip().lower()
    if configured and host == configured:
        return True
    return any(host.endswith(suffix) and len(host) > len(suffix) for suffix in _PUBLIC_DEMO_HOST_SUFFIXES)


def is_safe_demo_probe_url(url):
    """Reject SSRF-sensitive private, loopback, and link-local destinations."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "ip6-localhost") or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return "." in host
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved or addr.is_unspecified)


def init_demo_environment(local_gateway_starter):
    """Point NET_PROXY_CONFIG at an ephemeral sandbox and seed demo gateways/nodes."""
    sandbox_dir = Path(tempfile.mkdtemp(prefix="npt-demo-"))
    cfg_path = sandbox_dir / "config.json"
    os.environ["NET_PROXY_CONFIG"] = str(cfg_path)

    record = local_gateway_starter()
    local_gw_id = record["id"]

    seeded = {
        "web_port": int(os.environ.get("PORT", "8899")),
        "active_gateway_id": local_gw_id,
        "no_proxy": NO_PROXY,
        "gateways": [
            dict(record, is_default=True),
            {
                "id": "gw-edge-hub",
                "name": "Simulated Edge Hub Gateway",
                "host": "192.0.2.50",
                "port": 7890,
                "protocol": "http",
                "description": "RFC 5737 simulated LAN exit gateway for topology and node demo.",
                "is_default": False,
            },
        ],
        "clients": [
            {
                "id": "node-edge-gpu-01",
                "name": "edge-gpu-01 (Demo SSH)",
                "host": "192.0.2.10",
                "port": 22,
                "os_type": "linux",
                "access_mode": "ssh",
                "auth_type": "key",
                "ssh_user": "demo",
                "bound_gateway_id": "gw-edge-hub",
                "tags": ["gpu", "demo-ssh"],
                "description": "Simulated remote Linux workstation (RFC 5737 sandbox).",
                "identity_version": 1,
                "lifecycle_version": 1,
                "node_revision": 1,
                "binding_revision": 1,
                "is_proxy_enabled": False,
                "managed_state": "disabled",
                "verification": {
                    "verified": True,
                    "status": "disabled",
                    "verification_scope": "demo_sandbox",
                },
            },
            {
                "id": "node-docker-sim-02",
                "name": "ai-inference-box (Demo Docker)",
                "host": "192.0.2.11",
                "ssh_host": "192.0.2.11",
                "port": 22,
                "os_type": "docker",
                "access_mode": "docker_host",
                "auth_type": "key",
                "ssh_user": "demo",
                "container_name": "vllm-worker-demo",
                "bound_gateway_id": "gw-edge-hub",
                "tags": ["docker", "demo-container"],
                "description": "Simulated Docker worker container (RFC 5737 sandbox).",
                "identity_version": 1,
                "lifecycle_version": 1,
                "node_revision": 1,
                "binding_revision": 1,
                "is_proxy_enabled": False,
                "managed_state": "disabled",
                "verification": {
                    "verified": True,
                    "status": "disabled",
                    "verification_scope": "demo_sandbox",
                },
            },
        ],
        "archived_clients": [],
    }
    save_config(seeded)
    return sandbox_dir


def is_simulated_host(host):
    """Return True if host belongs to RFC 5737 TEST-NET ranges used by demo nodes."""
    try:
        addr = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    return (
        addr in ipaddress.ip_network("192.0.2.0/24")
        or addr in ipaddress.ip_network("198.51.100.0/24")
        or addr in ipaddress.ip_network("203.0.113.0/24")
    )


def demo_test_host(host, port):
    """Simulate a TCP ping check without probing external networks."""
    if is_simulated_host(host) or host in ("127.0.0.1", "localhost"):
        return {"success": True, "online": True, "latency_ms": 11.8, "error": None, "demo_simulated": True}
    return {
        "success": True,
        "online": False,
        "latency_ms": None,
        "error": "Demo Sandbox: external network hosts are not probed; use 192.0.2.x or the Local Observation Gateway.",
        "demo_simulated": True,
    }


def demo_preflight(req_json):
    """Simulate 3-stage SSH/Docker preflight verification cleanly."""
    host = (req_json.get("host") or "").strip()
    mode = (req_json.get("access_mode") or "ssh").strip().lower()
    container = (req_json.get("container_name") or "vllm-worker-demo").strip()
    if mode == "local" or is_simulated_host(host) or host in ("127.0.0.1", "localhost"):
        if mode == "docker_host":
            return {
                "success": True,
                "tcp_ok": True,
                "latency_ms": 12.4,
                "auth_ok": True,
                "demo_simulated": True,
                "message": f"[Demo Sandbox] Host reachable (12.4ms) and Docker container [{container}] is healthy.",
            }
        return {
            "success": True,
            "tcp_ok": True,
            "latency_ms": 11.2,
            "ssh_banner": "SSH-2.0-OpenSSH_9.6p1 DemoSandbox",
            "auth_ok": True,
            "auth_msg": "Demo sandbox SSH key verified",
            "demo_simulated": True,
            "message": "[Demo Sandbox] Preflight passed: TCP (11.2ms) + SSH banner + sandbox credential check.",
        }
    return {
        "success": False,
        "tcp_ok": False,
        "auth_ok": False,
        "demo_simulated": True,
        "message": "Demo Sandbox only simulates RFC 5737 hosts (192.0.2.x); arbitrary external SSH targets are disabled.",
    }


def demo_apply_node_proxy(target, action, gateway):
    """Simulate zero-pollution proxy activation and clean baseline restoration."""
    gw_id = (gateway or {}).get("id")
    gw_host = (gateway or {}).get("host", "192.0.2.50")
    gw_port = int((gateway or {}).get("port", 7890))
    if action == "on":
        return {
            "action": "on",
            "node_id": target.get("id"),
            "access_mode": target.get("access_mode", "ssh"),
            "returncode": 0,
            "managed_state": "enabled",
            "demo_simulated": True,
            "_node_baseline": {"execution_identity": {"user": "demo", "uid": 1000}, "demo": True},
            "verification": {
                "verified": True,
                "status": "enabled",
                "verification_scope": "demo_login_and_managed_files",
                "checks": {"managed_enabled": True, "identity": True, "owner": True, "login_proxy": True},
                "restored_environment": {
                    "context": "fresh_login_shell",
                    "proxy_present": True,
                    "matches_selected_gateway": True,
                    "observed": True,
                    "matched_gateway": {"id": gw_id, "host": gw_host, "port": gw_port},
                },
            },
        }
    return {
        "action": "off",
        "node_id": target.get("id"),
        "access_mode": target.get("access_mode", "ssh"),
        "returncode": 0,
        "managed_state": "disabled",
        "demo_simulated": True,
        "_node_baseline": {"execution_identity": {"user": "demo", "uid": 1000}, "demo": True},
        "verification": {
            "verified": True,
            "status": "disabled",
            "verification_scope": "demo_login_and_managed_files",
            "checks": {"managed_enabled": True, "identity": True, "owner": True, "login_proxy": True},
            "restored_environment": {
                "context": "fresh_login_shell",
                "proxy_present": False,
                "matches_selected_gateway": False,
                "observed": True,
            },
        },
    }


def demo_check_node_requests(target, gateway, target_url):
    """Return realistic dual-path HTTP telemetry for simulated demo nodes."""
    gateway = gateway or {}
    enabled = bool(target.get("is_proxy_enabled"))
    gw_host = gateway.get("host", "192.0.2.50")
    gw_port = int(gateway.get("port", 7890)) if gateway.get("port") else 7890
    peer = {"ip": gw_host, "port": gw_port}
    url = target_url or DEFAULT_TEST_URL

    explicit = {
        "online": True,
        "success": True,
        "http_ok": True,
        "business_ok": True,
        "business_auth": {"status": "ok"},
        "latency_ms": 24.6,
        "transport": "ssh_docker_exec" if target.get("access_mode") == "docker_host" else "ssh",
        "request_mode": "explicit_proxy",
        "target_url": url,
        "request_url": url,
        "final_url": url,
        "gateway_id": gateway.get("id"),
        "stages": {"ssh": "passed", "docker_exec": "passed" if target.get("access_mode") == "docker_host" else "skipped",
                   "curl": "passed", "tcp": "passed", "tls": "passed", "http": "passed"},
        "auth_ok": True,
        "first_status": 200,
        "final_status": 200,
        "code": 200,
        "peer": peer,
        "connect_status": 200,
        "proxy_evidence": {"status": "selected_proxy", "source": "curl_peer", "peer": peer,
                           "expected_proxy": {"host": gw_host, "port": gw_port}},
        "status_line": "HTTP 200",
        "demo_simulated": True,
    }
    ordinary = {
        "online": True,
        "success": True,
        "http_ok": True,
        "business_ok": True,
        "business_auth": {"status": "ok"},
        "latency_ms": 21.3 if enabled else 18.5,
        "transport": explicit["transport"],
        "request_mode": "ordinary_request",
        "target_url": url,
        "request_url": url,
        "final_url": url,
        "gateway_id": gateway.get("id"),
        "stages": dict(explicit["stages"]),
        "auth_ok": True,
        "first_status": 200,
        "final_status": 200,
        "code": 200,
        "peer": peer if enabled else {"ip": "93.184.216.34", "port": 443},
        "connect_status": 200 if enabled else None,
        "proxy_evidence": {
            "status": "matches_explicit_peer" if enabled else "different_peer",
            "source": "curl_peer",
            "peer": peer if enabled else {"ip": "93.184.216.34", "port": 443},
            "expected_proxy": {"host": gw_host, "port": gw_port},
        },
        "status_line": "HTTP 200",
        "demo_simulated": True,
    }
    return {
        **ordinary,
        "success": True,
        "node_id": target.get("id"),
        "gateway_id": gateway.get("id"),
        "binding_revision": target.get("binding_revision", 0),
        "node_revision": target.get("node_revision", 0),
        "managed_state": target.get("managed_state", "disabled"),
        "verification": target.get("verification", {"verified": True, "status": "disabled"}),
        "explicit_proxy": explicit,
        "ordinary_request": ordinary,
        "message": f"[Demo Sandbox] Explicit proxy: HTTP 200; Ordinary request: HTTP 200 ({'routed via gateway' if enabled else 'direct baseline'}).",
        "demo_simulated": True,
    }


def demo_probe_result(url, proxy_url_str):
    """Return a clean simulated HTTP probe result for simulated gateways or restricted targets."""
    return {
        "status": "online",
        "success": True,
        "http_ok": True,
        "url": url,
        "request_url": url,
        "final_url": url,
        "proxy_url": proxy_url_str,
        "method": "GET",
        "code": 200,
        "first_status": 200,
        "final_status": 200,
        "connect_status": 200,
        "response_received": True,
        "path_verified": True,
        "tcp_ok": True,
        "tcp_latency_ms": 14.2,
        "latency_ms": 29.4,
        "headers": "HTTP/1.1 200 Connection Established\r\nHTTP/2 200\r\ncontent-type: text/html; charset=utf-8\r\nx-npt-sandbox: demo\r\n",
        "preview": "[Demo Sandbox] Simulated HTTP 200 response through " + proxy_url_str + " -> " + url,
        "preview_truncated": False,
        "demo_simulated": True,
    }
