"""Start Dhana:  python -m dhana"""
from __future__ import annotations

import logging
import os
import socket
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # never go online at run time

import uvicorn  # noqa: E402

from . import ROOT  # noqa: E402
from .config import load_config  # noqa: E402


def lan_ips() -> list[str]:
    ips = set()
    try:  # the address used for the local network (no packet is sent; works offline too)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    (ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(ROOT / "logs" / "dhana.log", encoding="utf-8")],
    )
    # A browser closing a kept-alive connection is normal; Windows' event loop logs it as an error. Hide that.
    class _DropResets(logging.Filter):
        def filter(self, record):
            return not (record.exc_info and isinstance(record.exc_info[1], (ConnectionResetError, ConnectionAbortedError)))
    logging.getLogger("asyncio").addFilter(_DropResets())
    cfg = load_config()["server"]
    port = int(cfg["port"])
    plain = "--http" in sys.argv  # this PC only, plain http (testing; localhost still counts as secure for the mic)
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    cert, key = ROOT / "certs" / "dhana.pem", ROOT / "certs" / "dhana-key.pem"
    https = cert.exists() and key.exists() and not plain
    host = cfg["host"] if https else "127.0.0.1"
    scheme = "https" if https else "http"

    print("\n  Dhana is starting...")
    print(f"    This PC:        {scheme}://localhost:{port}")
    if https:
        for ip in lan_ips():
            print(f"    Other devices:  https://{ip}:{port}")
    else:
        tool = "scripts\\make_cert.ps1" if os.name == "nt" else "./scripts/make_cert.sh"
        print(f"    (No certificate found - only this PC can connect. Run {tool})")
    print(f"    Admin:          {scheme}://localhost:{port}/admin\n")

    config = uvicorn.Config(
        "dhana.server:app", host=host, port=port, log_level="warning",
        ssl_certfile=str(cert) if https else None, ssl_keyfile=str(key) if https else None,
    )
    # One socket for IPv6 *and* IPv4. Without it, "localhost" (tried as ::1 first on Windows)
    # waits ~2 s per connection before falling back to IPv4.
    if host != "0.0.0.0":  # no certificate: this PC only (plain IPv4 loopback)
        uvicorn.Server(config).run()
        return
    v6_host = "::"
    try:
        sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    except OSError:  # IPv6 switched off (some Linux setups): IPv4 only
        uvicorn.Server(config).run()
        return
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if hasattr(socket, "SO_EXCLUSIVEADDRUSE")
                    else socket.SO_REUSEADDR, 1)
    sock.bind((v6_host, port))
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
