"""
Repository URL validation to prevent SSRF attacks.

Validates and normalizes repository URLs, rejecting dangerous patterns
like file://, ftp://, localhost, private IPs, and internal domains.
"""
import re
import ipaddress
from urllib.parse import urlparse, urlunparse
from typing import Optional, Tuple
import logging

logger = logging.getLogger(__name__)


# Blocked URL schemes
BLOCKED_SCHEMES = {
    "file",
    "ftp",
    "sftp",
    "data",
    "javascript",
    "vbscript",
}

# Blocked hostnames (localhost variants)
BLOCKED_HOSTNAMES = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "::1",
    "[::1]",
}

# Private IP ranges (RFC 1918 + RFC 4193)
PRIVATE_IP_RANGES = [
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv6Network("fc00::/7"),
]

# Internal domain patterns
INTERNAL_DOMAIN_PATTERNS = [
    r"\.local$",
    r"\.internal$",
    r"\.private$",
    r"\.corp$",
    r"\.intranet$",
]

# Allowed Git providers
ALLOWED_PROVIDERS = {
    "github.com",
    "gitlab.com",
    "bitbucket.org",
    "git.sr.ht",
    "codeberg.org",
    "gitea.com",
    "gitee.com",
}


def is_private_ip(ip_str: str) -> bool:
    """Check if IP address is in private range."""
    try:
        ip = ipaddress.ip_address(ip_str.strip("[]"))
        if isinstance(ip, ipaddress.IPv6Address):
            # Check IPv6 private ranges
            return ip.is_private
        else:
            # Check IPv4 private ranges
            for network in PRIVATE_IP_RANGES:
                if ip in network:
                    return True
            return ip.is_private
    except ValueError:
        return False


def is_internal_domain(hostname: str) -> bool:
    """Check if hostname is an internal domain."""
    hostname_lower = hostname.lower()
    for pattern in INTERNAL_DOMAIN_PATTERNS:
        if re.search(pattern, hostname_lower):
            return True
    return False


def normalize_url(url: str) -> str:
    """Normalize URL by removing trailing slashes and standardizing format."""
    parsed = urlparse(url.strip())
    
    # Remove trailing slash from path
    path = parsed.path.rstrip("/")
    
    # Reconstruct URL
    normalized = urlunparse((
        parsed.scheme,
        parsed.netloc,
        path,
        parsed.params,
        parsed.query,
        parsed.fragment
    ))
    
    return normalized


def validate_repository_url(url: str) -> Tuple[bool, Optional[str]]:
    """
    Validate repository URL for SSRF prevention.
    
    Returns (is_valid, error_message)
    """
    try:
        # Normalize URL first
        url = normalize_url(url)
        
        # Parse URL
        parsed = urlparse(url)
        
        # Check scheme
        if not parsed.scheme:
            return False, "URL must include scheme (e.g., https://)"
        
        if parsed.scheme.lower() in BLOCKED_SCHEMES:
            return False, f"Blocked URL scheme: {parsed.scheme}"
        
        if parsed.scheme not in ("http", "https", "git", "ssh"):
            return False, f"Unsupported URL scheme: {parsed.scheme}. Use http, https, git, or ssh"
        
        # Extract hostname
        hostname = parsed.hostname
        if not hostname:
            return False, "URL must include a valid hostname"
        
        # Check for blocked hostnames
        if hostname.lower() in BLOCKED_HOSTNAMES:
            return False, f"Blocked hostname: {hostname}"
        
        # Check for private IPs
        if is_private_ip(hostname):
            return False, f"Private IP addresses are not allowed: {hostname}"
        
        # Check for internal domains
        if is_internal_domain(hostname):
            return False, f"Internal domains are not allowed: {hostname}"
        
        # Validate against allowed providers (soft check - warn but allow)
        hostname_parts = hostname.lower().split(".")
        domain = ".".join(hostname_parts[-2:]) if len(hostname_parts) >= 2 else hostname
        
        if domain not in ALLOWED_PROVIDERS:
            logger.warning(f"Uncommon Git provider: {domain}. Proceeding with caution.")
        
        # Check for suspicious patterns in path
        if re.search(r"\.\./", parsed.path):
            return False, "Path traversal detected in URL"
        
        if re.search(r"[<>\"'&|;`]", url):
            return False, "URL contains suspicious characters"
        
        # Check URL length
        if len(url) > 2048:
            return False, "URL too long (max 2048 characters)"
        
        return True, None
        
    except Exception as e:
        logger.error(f"URL validation error: {e}")
        return False, f"URL validation failed: {str(e)}"


def validate_git_url(url: str) -> Tuple[bool, Optional[str]]:
    """
    Validate Git-specific URL format.
    
    Returns (is_valid, error_message)
    """
    is_valid, error = validate_repository_url(url)
    if not is_valid:
        return False, error
    
    # Additional Git-specific validation
    parsed = urlparse(url)
    
    # SSH URLs should have git@ format
    if parsed.scheme == "ssh":
        if not parsed.netloc.startswith("git@"):
            return False, "SSH URLs must use git@ format (e.g., git@github.com:user/repo.git)"
    
    # Git URLs should end with .git or be a valid HTTPS URL
    if parsed.scheme in ("git", "ssh"):
        if not parsed.path.endswith(".git"):
            logger.warning(f"Git URL does not end with .git: {url}")
    
    return True, None


def sanitize_url_for_display(url: str) -> str:
    """
    Sanitize URL for display/logging by removing sensitive parts.
    """
    parsed = urlparse(url)
    
    # Remove credentials if present
    if "@" in parsed.netloc:
        netloc = parsed.netloc.split("@")[-1]
    else:
        netloc = parsed.netloc
    
    sanitized = urlunparse((
        parsed.scheme,
        netloc,
        parsed.path,
        parsed.params,
        "",  # Remove query
        ""   # Remove fragment
    ))
    
    return sanitized
