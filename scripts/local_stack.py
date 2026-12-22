"""Boot a separate synthetic-only development project. Never import an operator .env."""
import argparse
import base64
import os
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("up", "stop", "status", "config"), default="up", nargs="?")
    action = parser.parse_args().action
    config = ROOT / ".env.local-stack"
    if not config.exists():
        with config.open("x", encoding="ascii") as out:
            if os.name != "nt":
                config.chmod(0o600)
            for key in ("ADMIN", "RUNTIME", "AUTH"):
                print(f"CG_DEV_{key}={secrets.token_urlsafe(36)}", file=out)
            print("CG_DEV_KEY=" + base64.b64encode(secrets.token_bytes(32)).decode(), file=out)
    args = {"up": ["up", "--build", "--wait", "--wait-timeout", "240"],
            "stop": ["stop"], "status": ["ps"], "config": ["config", "--quiet"]}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CG_DEV_", "COMPOSE_"))}
    command = ["docker", "compose", "-p", "cod-guard-local", "--env-file", str(config), "-f", "compose.local.yml"]
    try:
        subprocess.run(command + args[action], check=True, cwd=ROOT, env=env)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("Local stack failed. Check Docker Desktop, available ports and compose logs.") from None
    if action == "up":
        print("Merchant portal http://localhost:5173  |  Buyer http://localhost:5173/buyer")
        print("Local mail http://localhost:8025  |  Use synthetic data only.")


if __name__ == "__main__":
    main()
