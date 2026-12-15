"""Call COD-Guard's sandbox controls from the presentation machine."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

import httpx


KEY_FILE = Path(__file__).resolve().parents[1] / ".env.presentation-agent"


def command(client, action, order):
    path = f"/presentation/orders/{order}"
    if action == "send":
        response = client.post(f"{path}/send")
    else:
        response = client.get(f"{path}/delivery" if action == "delivery" else path)
    if response.is_error:
        raise RuntimeError(f"COD-Guard returned {response.status_code}: {response.json()['detail']}")
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "send", "delivery"))
    parser.add_argument("order", help="Numeric ID in the Shopify Admin order URL")
    parser.add_argument("--port", type=int, default=8000, help="Loopback port for COD-Guard")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{1,20}", args.order) or not 1 <= args.port <= 65535:
        parser.error("Supply a numeric Shopify order ID and a valid port")
    try:
        key = os.environ.get("COD_GUARD_PRESENTATION_KEY") or KEY_FILE.read_text(encoding="utf-8-sig").strip()
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", trust_env=False,
                          headers={"Authorization": f"Bearer {key}"}, timeout=20) as client:
            print(json.dumps(command(client, args.action, args.order), indent=2))
    except (OSError, RuntimeError, ValueError, KeyError, httpx.HTTPError) as exc:
        print(f"Presentation command failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
