"""Read-only transport and inspection tool. Has no diagnostic logic."""
from http.client import HTTPConnection
import argparse
import json
from tracepilot.providers import strict_json

SOURCES = ("lineage", "metrics", "runs", "contracts", "changes")
MAX_BYTES = 512 * 1024


def read(source, port=8765):
    """Fixed loopback host, GET-only allowlist, no redirects or proxies."""
    if source not in ("alert", *SOURCES):
        raise ValueError("Unknown telemetry source")
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/" + source)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("Telemetry unavailable: HTTP " + str(response.status))
        payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise OSError("Telemetry response exceeds size limit")
        return strict_json(payload)
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("alert", *SOURCES))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.source:
            print(json.dumps(read(args.source, args.port), indent=2))
        else:
            print(json.dumps(read("alert", args.port), indent=2))
            for source in SOURCES:
                data = read(source, args.port)
                gap = data["unavailable_after"]
                print(source.ljust(12), len(data["records"]), "records",
                      " | gap after " + gap if gap else "")
            print("Telemetry reachable. No AI diagnosis has been run.")
    except (OSError, ValueError) as error:
        raise SystemExit("Check the lab and port. " + str(error))
