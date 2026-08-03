from __future__ import annotations

import logging
import socket
import threading
import time
import webbrowser

import uvicorn

from subtrans.app import create_app
from subtrans.config import load_config


def wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.2)
    return False


def open_setup_page(host: str, port: int) -> None:
    if wait_for_port(host, port):
        webbrowser.open(f"http://{host}:{port}/")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    config = load_config()
    first_run = not config.path.is_file()
    if first_run:
        config.save()

    app = create_app(config)
    address = f"http://{config.host}:{config.port}"

    print()
    print("  Kotoba")
    print(f"  {address}")
    print()

    if config.is_ready():
        print(f"  Translating {config.source_lang or 'auto'} -> {config.target_lang}")
        print(f"  using {config.engine}, original line kept: {'yes' if config.dual else 'no'}")
        print()
        print("  Leave this window open while watching. Close it to stop.")
    else:
        print(f"  Not set up yet: the {config.engine} engine still needs an API key.")
        print(f"  Opening {address} so you can add one.")
        threading.Thread(target=open_setup_page, args=(config.host, config.port), daemon=True).start()

    print()
    uvicorn.run(app, host=config.host, port=config.port, log_level="warning")


if __name__ == "__main__":
    main()
