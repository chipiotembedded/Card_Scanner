"""Development server.

    python run.py              # http://localhost:5000 (camera works on localhost)
    python run.py --https      # https://<your-LAN-IP>:5000 with a self-signed cert,
                               # so you can open it on your phone and use the camera

For production use gunicorn behind an HTTPS reverse proxy:
    gunicorn -w 2 -b 0.0.0.0:8000 "cardscanner:create_app()"
"""
import argparse
import socket

from cardscanner import create_app


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--https", action="store_true", help="serve over HTTPS with a self-signed certificate")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    app = create_app()
    scheme = "https" if args.https else "http"
    print(f"\n  Card Scanner running at {scheme}://127.0.0.1:{args.port}")
    print(f"  On your phone (same Wi-Fi): {scheme}://{lan_ip()}:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=args.debug, ssl_context="adhoc" if args.https else None)
