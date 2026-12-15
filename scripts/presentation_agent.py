"""Call COD-Guard's demo controls from the presentation machine."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import webbrowser

import httpx
from backend.app.presentation_card import render_card
from backend.app.presentation_link import presentation_origin


KEY_FILE = Path(__file__).resolve().parents[1] / ".env.presentation-agent"


def command(client, action, order):
    path = f"/presentation/orders/{order}"
    if action in ("send", "phone"):
        response = client.post(f"{path}/{action}")
    else:
        response = client.get(f"{path}/delivery" if action == "delivery" else path)
    if response.is_error:
        raise RuntimeError(f"COD-Guard returned {response.status_code}: {response.json()['detail']}")
    return response.json()


def phone_card(order, origin, issued, output):
    link = presentation_origin(origin, allow_lan=True) + issued["path"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_card(order, link), encoding="utf-8")
    return output.resolve()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "phone", "send", "delivery"))
    parser.add_argument("order", help="Numeric ID in the Shopify Admin order URL")
    parser.add_argument("--port", type=int, default=8000, help="Loopback port for COD-Guard")
    parser.add_argument("--phone-origin", default=os.environ.get("COD_GUARD_PRESENTATION_PHONE_ORIGIN"))
    parser.add_argument("--open", action="store_true", help="Open the QR card on the presentation laptop")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{1,20}", args.order) or not 1 <= args.port <= 65535:
        parser.error("Supply a numeric Shopify order ID and a valid port")
    if args.action == "phone" and not args.phone_origin:
        parser.error("Supply --phone-origin for the local phone relay")
    try:
        key = os.environ.get("COD_GUARD_PRESENTATION_KEY") or KEY_FILE.read_text(encoding="utf-8-sig").strip()
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", trust_env=False,
                          headers={"Authorization": f"Bearer {key}"}, timeout=20) as client:
            result = command(client, args.action, args.order)
        if args.action == "phone":
            output = KEY_FILE.parent / "host-data/presentation-phone.html"
            card = phone_card(args.order, args.phone_origin, result, output)
            if args.open:
                webbrowser.open(card.as_uri())
            result = {"mode": result["mode"], "expires_in_seconds": result["expires_in_seconds"], "qr_card": str(card)}
        print(json.dumps(result, indent=2))
    except (OSError, RuntimeError, ValueError, KeyError, httpx.HTTPError) as exc:
        print(f"Presentation command failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
