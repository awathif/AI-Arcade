"""Linux namespace packet proof for disposable Arcade sign-in requests."""

import argparse
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import secrets
import socket
import ssl
import struct
import threading
import time


def capture(port, tls, ca, output):
    sentinel = ("disposable-" + secrets.token_hex(20)).encode()
    request = json.dumps({"email": "arcade-transport@example.invalid",
                          "password": sentinel.decode()}).encode()
    with socket.socket() as client, socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as packets:
        client.settimeout(15)
        client.bind(("127.0.0.1", 0))
        source = client.getsockname()[1]
        packets.bind(("lo", 0))
        packets.settimeout(0.2)
        stop = threading.Event()
        frames = {}

        def read_packets():
            while not stop.is_set():
                try:
                    frame = packets.recv(65535)
                except TimeoutError:
                    continue
                if len(frame) < 54 or frame[12:14] != b"\x08\x00" or frame[23] != 6:
                    continue
                start = 14 + (frame[14] & 15) * 4
                src, dst, seq = struct.unpack_from("!HHI", frame, start)
                end = start + (frame[start + 12] >> 4) * 4
                if (src, dst) == (source, port) and end < len(frame):
                    frames.setdefault(seq, (time.time_ns(), frame, frame[end:]))

        thread = threading.Thread(target=read_packets)
        thread.start()
        try:
            client.connect(("127.0.0.1", port))
            context = ssl.create_default_context(cafile=ca) if tls else None
            stream = context.wrap_socket(client, server_hostname="arcade.localhost") if tls else client
            protocol = stream.version() if tls else "HTTP/1.1"
            head = (f"POST /api/auth/login HTTP/1.1\r\nHost: {'arcade.localhost' if tls else 'localhost'}\r\n"
                    f"Content-Type: application/json\r\nContent-Length: {len(request)}\r\n"
                    "Connection: close\r\n\r\n").encode()
            stream.sendall(head + request)
            response = http.client.HTTPResponse(stream)
            response.begin()
            response.read()
            status = response.status
            stream.close()
        finally:
            stop.set()
            thread.join()

    payload = b"".join(entry[2] for _, entry in sorted(frames.items()))
    if output:
        path = Path(output)
        fd = path.open("xb")
        with fd as pcap:
            pcap.write(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
            for stamp, frame, _ in frames.values():
                seconds, ns = divmod(stamp, 1_000_000_000)
                pcap.write(struct.pack("<IIII", seconds, ns // 1000, len(frame), len(frame)))
                pcap.write(frame)
    assert status == 401 and len(payload) > 0 and (sentinel in payload) is not tls
    return {"protocol": protocol, "http_status": status, "capture_layer": "Linux AF_PACKET, loopback",
            "unique_client_payload_packets": len(frames), "client_payload_bytes": len(payload),
            "disposable_password_visible": sentinel in payload, "certificate_verified": tls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--ca")
    parser.add_argument("--pcap")
    args = parser.parse_args()
    result = capture(args.port, bool(args.ca), args.ca, args.pcap)
    if args.ca:
        connection = http.client.HTTPConnection("127.0.0.1", 80, timeout=15)
        connection.request("GET", "/login", headers={"Host": "arcade.localhost"})
        response = connection.getresponse()
        redirect = response.getheader("Location")
        assert response.status == 308 and redirect == "https://arcade.localhost/login"
        result.update(redirect_http_status=response.status, redirect_target=redirect)
        connection.close()
    result["checked_at_utc"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
