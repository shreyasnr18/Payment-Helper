import html
import ipaddress
import os
import re
import socket
import urllib.parse

# #81 Content Security Policy, #82 Security Headers, #83 Clickjacking Protection
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://googleapis.com; "
    "font-src 'self' https://gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self';"
)

def apply_web_security_headers(handler, trace_id: str):
    handler.send_header("X-Trace-Id", trace_id)
    handler.send_header("Content-Security-Policy", CSP_POLICY)
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    handler.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
    handler.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")

# #31 XSS Safe Output Encoding
def escape_xss(text: str) -> str:
    return html.escape(str(text), quote=True)

# #88 Mass Assignment Protection: Strip any unauthorized fields from client JSON
def filter_allowed_fields(payload: dict, allowed_fields: set[str]) -> dict:
    return {k: v for k, v in payload.items() if k in allowed_fields}

# #7 Input Validation, #30 SQLi Pattern Guard, #39 Server-Side Validation, #87 Command Injection Guard
PAN_PATTERN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
MERCHANT_ID_PATTERN = re.compile(r"^[A-Z0-9_]{4,32}$")
SHELL_METACHARS = re.compile(r"[;&|`$><\\\n\r]")

def validate_payout_input(amount: float, merchant_id: str, note: str) -> tuple[bool, str]:
    if not (0.01 <= amount <= 10000000.0):
        return False, "Amount out of permitted bounds"
    if not MERCHANT_ID_PATTERN.match(merchant_id):
        return False, "Invalid merchant_id format"
    if len(note.strip()) == 0 or len(note) > 120 or SHELL_METACHARS.search(note):
        return False, "Invalid or unsafe contract note"
    return True, "OK"

# #40 File Upload Security (Size, Extension, Magic Bytes)
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB strict cap
ALLOWED_UPLOAD_EXTS = {".pdf", ".txt", ".png", ".jpg", ".jpeg"}

def validate_uploaded_file(filename: str, raw_bytes: bytes) -> tuple[bool, str]:
    if len(raw_bytes) == 0 or len(raw_bytes) > MAX_UPLOAD_BYTES:
        return False, "File exceeds 5 MB limit or is empty"
    ext = os.path.splitext(filename.lower())[1]
    if ext not in ALLOWED_UPLOAD_EXTS:
        return False, f"Unsupported file extension: {ext}"
    if ext == ".pdf" and not raw_bytes.startswith(b"%PDF-"):
        return False, "Invalid PDF file header"
    return True, "OK"

# #86 Path Traversal Prevention
def resolve_safe_path(base_dir: str, relative_target: str) -> str:
    real_base = os.path.realpath(base_dir)
    candidate = os.path.realpath(os.path.join(real_base, relative_target))
    if not (candidate == real_base or candidate.startswith(real_base + os.sep)):
        raise PermissionError("Path traversal attempt blocked")
    return candidate

# #85 Open Redirect Prevention
def validate_safe_redirect(target_url: str, allowed_hosts: set[str]) -> str:
    parsed = urllib.parse.urlparse(target_url)
    if not parsed.netloc and parsed.path.startswith("/") and not parsed.path.startswith("//"):
        return target_url
    if parsed.scheme == "https" and parsed.hostname in allowed_hosts:
        return target_url
    return "/"

# #84 SSRF Prevention: Block private/loopback/link-local IP targets after DNS resolution
def validate_outbound_webhook_url(url: str) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False, "Only HTTPS URLs with valid hostnames are allowed"
    try:
        resolved_ips = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, None)}
    except socket.gaierror:
        return False, "DNS resolution failed"
    for ip_str in resolved_ips:
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False, f"SSRF blocked private/internal IP: {ip_str}"
    return True, "OK"

# #32 CSRF Origin/Header Verification for state-changing browser requests
def verify_csrf_origin(headers, expected_host: str = "127.0.0.1:8000") -> bool:
    origin = headers.get("Origin", "")
    if not origin:
        return True  # Non-browser signed API clients use X-SentiPay-Signature
    parsed = urllib.parse.urlparse(origin)
    return parsed.netloc in {expected_host, "localhost:8000"}

