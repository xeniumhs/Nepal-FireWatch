"""Check a local or deployed Streamlit app's unauthenticated health endpoint."""

import argparse
from urllib.parse import urlparse

import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="For example http://localhost:8501")
    args = parser.parse_args()
    parsed = urlparse(args.base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        parser.error("base_url must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        parser.error("Do not include credentials in base_url")

    health_url = f"{args.base_url.rstrip('/')}/_stcore/health"
    try:
        response = requests.get(health_url, timeout=(3, 10))
    except requests.RequestException as exc:
        raise SystemExit(
            f"Health check failed ({type(exc).__name__}); check URL and connectivity."
        ) from None
    if response.status_code != 200 or response.text.strip().lower() != "ok":
        raise SystemExit(f"Health check failed: HTTP {response.status_code}.")
    print("Streamlit health check passed.")


if __name__ == "__main__":
    main()
