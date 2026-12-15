"""Call COD-Guard's demo controls from the presentation machine."""

import argparse
from base64 import b64encode
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit
import webbrowser

import httpx
import qrcode
from qrcode.image.pure import PyPNGImage

from backend.app.presentation_link import local_ip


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
    parts = urlsplit(origin)
    if (parts.scheme != "http" or parts.path not in ("", "/") or parts.username or not parts.port
            or parts.query or parts.fragment):
        raise ValueError("Use the relay origin, for example http://192.168.1.20:8011")
    host = local_ip(parts.hostname)
    link = f"http://{host}:{parts.port}{issued['path']}"
    whatsapp = "https://wa.me/?" + urlencode({"text": f"COD-Guard classroom test order {order}: {link}"})
    with BytesIO() as png:
        qrcode.make(link, image_factory=PyPNGImage).save(png)
        data = b64encode(png.getvalue()).decode("ascii")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(f'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Verify test order | COD-Guard</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#edf4f2;color:#162f2d;font:1rem/1.5 'Segoe UI',system-ui,sans-serif}}
main{{width:min(92%,66rem);margin:clamp(1rem,8vh,6rem) auto;border:1px solid #b6ccc5;border-radius:1.25rem;
overflow:hidden;background:#fcfffd}}header{{padding:1rem 2rem;background:#143e38;color:#fff;font-weight:750}}
article{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:2rem;
padding:clamp(1.25rem,5vw,4rem);align-items:center}}h1{{font:700 clamp(2.4rem,5vw,4rem)/1 Georgia,serif;margin:.6rem 0 1rem}}
strong{{color:#0c594d}}p{{color:#3d5c56;max-width:32ch}}img{{width:min(100%,23rem);justify-self:center;border:1px solid #b6ccc5}}
a{{color:#0c594d;display:inline-block;margin:0 1rem .6rem 0;text-underline-offset:.18em;font-weight:650}}
</style><main><header>COD-Guard</header><article><section>
<strong>Classroom test order #{escape(order)}</strong><h1>Verify on your phone</h1>
<p>Join the same Wi-Fi as this laptop, then scan the code. The link is valid for five minutes.</p>
<a href="{escape(link)}" rel="noreferrer">Open buyer page</a>
<a href="{escape(whatsapp)}" target="_blank" rel="noreferrer">Share manually in WhatsApp</a>
</section><img alt="QR code for the buyer verification page" src="data:image/png;base64,{data}">
</article></main></html>''', encoding="utf-8")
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
