"""Start the inspector on loopback."""

from __future__ import annotations

import uvicorn

from live_graph_server.app import create_app
from live_graph_server.settings import bind_host, bind_port


def main() -> None:
    host = bind_host()
    # Compose publishes 127.0.0.1:8090 even when the process listens on 0.0.0.0 inside the container.
    if host == "0.0.0.0" and not _in_container():
        raise RuntimeError("live_graph refuses 0.0.0.0 outside Compose.")
    uvicorn.run(create_app(), host=host, port=bind_port(), log_level="info")


def _in_container() -> bool:
    return __import__("pathlib").Path("/.dockerenv").exists()


if __name__ == "__main__":
    main()
