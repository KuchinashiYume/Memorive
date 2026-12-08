"""PublicMetadataHttpTransport: HTTPS GETs without credentials or redirects to the ECB reference-rate
file (external_sources.py), with rate-limit back-off; apart from the model and API transports. Shared
HTTP helpers are in platform/public_http.py. On Windows the request goes through curl and Schannel so
the operating system's certificate store applies.
"""
from datetime import datetime, timezone
import os
import ipaddress
import socket
import subprocess
import time
from urllib.parse import urlsplit
from memorive.models.validation.transport import UrllibHttpTransport
from memorive.platform.public_http import MetadataResponse, curl_path
from memorive.desktop.settings.ecb_rates import ECB_ENDPOINT



def metadata_rate_limit(response, *, now=None):
    """Return a durable backoff projection for an explicit HTTP limit."""
    status = getattr(response, 'status_code', None)
    evidence = getattr(response, 'transport_evidence', {}) or {}
    headers = evidence.get('response_headers') or {}
    remaining = headers.get('x-ratelimit-remaining')
    if status not in {403, 429} or (status == 403 and remaining != '0'):
        return None
    current = int(time.time() if now is None else now)
    reset = headers.get('x-ratelimit-reset')
    retry_seconds = headers.get('retry-after')
    try:
        retry_epoch = int(reset) if reset is not None else current + int(retry_seconds)
    except (TypeError, ValueError):
        retry_epoch = current + 60
    retry_epoch = max(current + 1, retry_epoch)
    return {
        'status': 'RATE_LIMITED',
        'reason': 'EXTERNAL_METADATA_RATE_LIMITED',
        'retry_after': datetime.fromtimestamp(retry_epoch, timezone.utc).isoformat(),
        'rate_limit_reset': retry_epoch,
    }


class PublicMetadataHttpTransport(UrllibHttpTransport):
    @staticmethod
    def owns_public_route(url):
        return url == ECB_ENDPOINT

    def _public_route(self, url, mode, address):
        if not self.owns_public_route(url):
            raise ValueError('EXTERNAL_METADATA_ENDPOINT_NOT_PINNED')
        host = urlsplit(url).hostname
        from memorive.models.calls.network import resolve_proxy
        proxy = resolve_proxy(url, mode, address)
        if proxy:
            # CONNECT sends the exact allowlisted hostname to the configured
            # proxy. Local Fake-IP answers are not the destination of this route.
            return proxy, 'PINNED_HTTPS_PROXY_REMOTE_DNS'
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError('EXTERNAL_METADATA_DNS_FAILED')
        ips = [ipaddress.ip_address(x[4][0]) for x in addresses]
        fake_range = ipaddress.ip_network('198.18.0.0/15')
        if any(not ip.is_global and ip not in fake_range for ip in ips):
            raise ValueError('EXTERNAL_SOURCE_NONPUBLIC_ADDRESS')
        if any(ip in fake_range for ip in ips):
            # TUN Fake-IP is a routing token, not a private source endpoint.
            # Only exact built-in HTTPS URLs enter here; TLS still verifies
            # their original hostname and no redirects/credentials are allowed.
            return '', 'PINNED_HTTPS_TUN_FAKE_IP'
        return '', 'PUBLIC_DNS_DIRECT'

    def request(self, **kwargs):
        if os.name != "nt" or kwargs["url"] != ECB_ENDPOINT:
            return super().request(**kwargs)
        if kwargs["method"] != "GET" or kwargs.get("body") is not None:
            raise ValueError("EXTERNAL_METADATA_PUBLIC_GET_REQUIRED")
        headers = kwargs.get("headers", {})
        if any(k.lower() not in {"accept", "user-agent"} for k in headers):
            raise ValueError("EXTERNAL_METADATA_PUBLIC_CREDENTIAL_FORBIDDEN")
        timeout = kwargs["timeout_seconds"]
        if type(timeout) is not int or not 1 <= timeout <= 600:
            raise ValueError("EXTERNAL_METADATA_TIMEOUT_INVALID")
        limit = kwargs.get("max_response_bytes")
        if limit is not None and (type(limit) is not int or limit <= 0):
            raise ValueError("API_RESPONSE_LIMIT_INVALID")
        limit = min(limit or 262144, 262144)
        proxy, route = self._public_route(kwargs['url'], kwargs['proxy_mode'], kwargs['proxy_address'])
        args = [str(curl_path()), "--disable", "--silent", "--show-error",
                "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "0", "--ca-native",
                "--connect-timeout", str(min(timeout,10)), "--max-time", str(timeout),
                "--max-filesize", str(limit), "--proxy", proxy, "--noproxy", ""]
        for name, value in headers.items():
            if not isinstance(value, str) or "\r" in value or "\n" in value:
                raise ValueError("EXTERNAL_METADATA_HEADER_INVALID")
            args.extend(["--header", name + ": " + value])
        args.extend(["--write-out", "\n%{http_code}|%{ssl_verify_result}", ECB_ENDPOINT])
        # Do not read curlrc or CA-file overrides; Schannel uses the trusted OS store.
        env = {k:v for k,v in os.environ.items() if k.upper() not in
               {"CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
        try:
            response = subprocess.run(args, capture_output=True, timeout=timeout+3,
                                      creationflags=subprocess.CREATE_NO_WINDOW, env=env, shell=False)
        except subprocess.TimeoutExpired as error:
            raise ValueError("EXTERNAL_METADATA_TIMEOUT") from error
        except OSError as error:
            raise ValueError("EXTERNAL_METADATA_OS_TRANSPORT_UNAVAILABLE") from error
        if response.returncode:
            codes = {28:"EXTERNAL_METADATA_TIMEOUT", 51:"EXTERNAL_METADATA_TLS_CERTIFICATE",
                     58:"EXTERNAL_METADATA_TLS_CERTIFICATE", 60:"EXTERNAL_METADATA_TLS_CERTIFICATE",
                     77:"EXTERNAL_METADATA_TLS_CERTIFICATE", 35:"EXTERNAL_METADATA_TLS_CONNECTION",
                     63:"EXTERNAL_RESPONSE_ENVELOPE_EXCEEDED", 5:"EXTERNAL_METADATA_PROXY_UNAVAILABLE",
                     6:"EXTERNAL_METADATA_DNS_FAILED", 7:"EXTERNAL_METADATA_CONNECTION_FAILED"}
            raise ValueError(codes.get(response.returncode, "EXTERNAL_METADATA_FETCH_FAILED"))
        body, marker, suffix = response.stdout.rpartition(b"\n")
        try:
            status, verified = map(int, suffix.split(b"|"))
        except (ValueError, TypeError) as error:
            raise ValueError("EXTERNAL_METADATA_TRANSPORT_RESULT_INVALID") from error
        if not marker or not 100 <= status <= 599 or verified != 0:
            raise ValueError("EXTERNAL_METADATA_TLS_CERTIFICATE")
        if len(body) > limit:
            raise ValueError("EXTERNAL_RESPONSE_ENVELOPE_EXCEEDED")
        return MetadataResponse(status, body, {"id":"WINDOWS_SCHANNEL", "tls_verified":True,
                                               "hostname_verified":True, "destination_policy":route,
                                               "proxy_used":bool(proxy), "redirects_followed":False,
                                               "proxy_mode":kwargs["proxy_mode"]})
