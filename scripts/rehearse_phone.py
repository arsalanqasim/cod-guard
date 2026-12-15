"""Open a live phone link on a temporary synthetic checkout, without providers."""

import argparse
from contextlib import ExitStack
import os
from secrets import token_urlsafe
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
import webbrowser

import httpx

from backend.app.presentation_link import local_ip
from scripts import presentation_agent as agent
from scripts import rehearse_presentation as demo
from scripts.run_host import ROOT, stop, wait_http


def run(args):
    api = f"http://127.0.0.1:{args.api_port}"
    origin = f"http://{args.bind}:{args.port}"
    key = token_urlsafe(32)
    with ExitStack() as cleanup:
        folder = cleanup.enter_context(TemporaryDirectory(prefix="cod-guard-phone-"))
        settings = os.environ | demo.settings() | {
            "COD_GUARD_DATA_DIR": folder,
            "COD_GUARD_PRESENTATION_KEY": key,
            "COD_GUARD_PRESENTATION_TENANT": demo.TENANT,
            "COD_GUARD_PRESENTATION_SHOP": demo.STORE,
            "COD_GUARD_PRESENTATION_PHONE": f"+{demo.PHONE}",
            "COD_GUARD_PRESENTATION_TWILIO_SID": "",
            "COD_GUARD_PRESENTATION_TWILIO_TOKEN": "",
            "COD_GUARD_OFFLINE": "1",
        }
        child_options = {
            "cwd": ROOT, "env": settings,
            "creationflags": subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        }
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1",
             "--port", str(args.api_port), "--no-access-log"], **child_options)
        cleanup.callback(stop, backend)
        wait_http(f"{api}/health", [backend])
        relay = subprocess.Popen(
            [sys.executable, "-m", "scripts.presentation_phone_relay", "--bind", args.bind,
             "--port", str(args.port), "--api-port", str(args.api_port)], **child_options)
        cleanup.callback(stop, relay)
        wait_http(f"{origin}/health", [backend, relay])
        with httpx.Client(base_url=api, headers={"Authorization": f"Bearer {demo.OPERATOR_KEY}"},
                          trust_env=False, timeout=12) as setup:
            demo.shopify_checkout(setup)
        with httpx.Client(base_url=api, headers={"Authorization": f"Bearer {key}"},
                          trust_env=False, timeout=12) as seller:
            issued = agent.command(seller, "phone", "1001")
            path = issued["path"]
            card = agent.phone_card("1001", origin, issued, ROOT / "host-data/presentation-phone-rehearsal.html")
            print("Synthetic checkout #1001. The phone response is recorded live.", flush=True)
            if args.smoke:
                with httpx.Client(base_url=origin, trust_env=False, timeout=12) as phone:
                    demo.expect("Relay hides seller controls", phone.get("/presentation/orders/1001").status_code, 404)
                    demo.expect("Buyer page", phone.get(path).status_code, 200)
                    demo.expect("Cancel accepted", phone.post(path, data={"choice": "cancel"}).status_code, 200)
                    demo.expect("Duplicate response blocked", phone.post(path, data={"choice": "confirm"}).status_code, 409)
                demo.expect("Stored order decision", agent.command(seller, "inspect", "1001")["decision"], "HOLD_CANCEL")
                print("Relay, phone response and recorded decision verified.")
                return
            webbrowser.open(card.as_uri())
            print(f"QR card opened. Scan it within five minutes while this window stays open. {card}", flush=True)
            reported = False
            while backend.poll() is None and relay.poll() is None:
                if not reported:
                    status = agent.command(seller, "inspect", "1001")
                    if status["verified"]:
                        print(f"Phone reply recorded. Order #{status['shopify_order_id']}: "
                              f"{status['decision']}. Press Ctrl+C when done.", flush=True)
                        reported = True
                sleep(1)
            raise RuntimeError("The rehearsal server stopped")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", type=local_ip, required=True)
    parser.add_argument("--api-port", type=int, default=8012)
    parser.add_argument("--port", type=int, default=8013)
    parser.add_argument("--smoke", action="store_true", help="Exercise the link using HTTP from this machine")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.api_port <= 65535 or args.port == args.api_port:
        parser.error("Supply distinct valid API and relay ports")
    try:
        run(args)
    except KeyboardInterrupt:
        return
    except (OSError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        parser.exit(1, f"Phone rehearsal failed: {exc}\n")


if __name__ == "__main__":
    main()
