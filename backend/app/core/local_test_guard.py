"""Guards for scripts that should only use a local Supabase instance."""
from ipaddress import ip_address
from urllib.parse import urlsplit


def require_local_supabase_url(
    url: str,
    variable_name: str = "SUPABASE_URL",
) -> None:
    """Reject test runs unless Supabase resolves to a loopback host."""
    try:
        host = urlsplit(url).hostname
    except ValueError as error:
        raise ValueError(f"Refusing test run: {variable_name} is invalid.") from error

    normalized_host = host.rstrip(".").lower() if host else ""
    try:
        is_loopback = ip_address(normalized_host).is_loopback
    except ValueError:
        is_loopback = normalized_host == "localhost"

    if not is_loopback:
        display_host = normalized_host or "(missing)"
        raise ValueError(
            f"Refusing test run: {variable_name} host '{display_host}' is not local."
        )
