import os
import threading

from supabase import Client, create_client, ClientOptions
import config.settings

_thread_local = threading.local()


def _credentials() -> tuple:
    url = (
        getattr(config.settings, "SUPABASE_URL", "")
        or os.getenv("SUPABASE_URL", "")
    )
    key = (
        getattr(config.settings, "SUPABASE_SERVICE_KEY", "")
        or os.getenv("SUPABASE_SERVICE_KEY", "")
    )
    return str(url or "").strip(), str(key or "").strip()


def is_configured() -> bool:
    url, key = _credentials()
    return bool(url and key)


def get_client():
    """Return a Supabase client when cloud credentials exist, otherwise None."""
    url, key = _credentials()
    if not url or not key:
        return None

    # Check if config changed and recreate if needed
    if hasattr(_thread_local, "client"):
        if getattr(_thread_local, "client_url", None) != url or getattr(_thread_local, "client_key", None) != key:
            if hasattr(_thread_local, "client"):
                delattr(_thread_local, "client")

    if not hasattr(_thread_local, "client"):
        _thread_local.client = create_client(
            url,
            key,
            options=ClientOptions(
                postgrest_client_timeout=10,
                storage_client_timeout=10
            )
        )
        _thread_local.client_url = url
        _thread_local.client_key = key
    return _thread_local.client


if __name__ == "__main__":
    client = get_client()
    print(f"[Supabase] Client initialized: {bool(client)}")
