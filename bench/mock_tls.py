import asyncio, json, os, ssl, sys, time

# Local Hacker News API stand-in for benchmarks. Serves TLS by default with the
# test certificate in this directory; set MOCK_TLS=0 for plain HTTP.
# MOCK_LATENCY_MS delays every response. /__stats reports connection and request counts.

LATENCY = float(os.environ.get("MOCK_LATENCY_MS", "0")) / 1000.0
PORT = int(os.environ.get("MOCK_PORT", "18443"))
TLS = os.environ.get("MOCK_TLS", "1") == "1"
HERE = os.path.dirname(os.path.abspath(__file__))

IDS = list(range(50000001, 50000501))
IDS_BYTES = json.dumps(IDS).encode()
ITEMS = {}
for idx, sid in enumerate(IDS):
    obj = {"id": sid, "title": f"Mock Hacker News Story #{idx + 1}: Systems Languages in 2026",
           "by": f"user{idx % 50}", "score": (idx * 7) % 500 + 1, "descendants": (idx * 3) % 200,
           "time": 1766530000 + idx, "type": "story"}
    if idx % 10 != 0:
        obj["url"] = f"https://example.org/posts/{sid}"
    ITEMS[f"/v0/item/{sid}.json"] = json.dumps(obj).encode()

stats = {"conns": 0, "reqs": 0, "alpn": {}}


def resp(status, body):
    head = ("HTTP/1.1 %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"
            % (status, len(body))).encode()
    return head + body


async def handle(reader, writer):
    stats["conns"] += 1
    sslobj = writer.get_extra_info("ssl_object")
    if sslobj is not None:
        a = sslobj.selected_alpn_protocol() or "none"
        stats["alpn"][a] = stats["alpn"].get(a, 0) + 1
    try:
        while True:
            try:
                head = await reader.readuntil(b"\r\n\r\n")
            except (asyncio.IncompleteReadError, ConnectionResetError):
                return
            line = head.split(b"\r\n", 1)[0].decode("latin1")
            parts = line.split(" ")
            path = parts[1].split("?")[0] if len(parts) > 1 else "/"
            stats["reqs"] += 1
            if LATENCY:
                await asyncio.sleep(LATENCY)
            if path == "/__stats":
                out = resp("200 OK", json.dumps(stats).encode())
            elif path == "/__reset":
                stats.update({"conns": 0, "reqs": 0, "alpn": {}})
                out = resp("200 OK", b"{}")
            elif path == "/v0/topstories.json":
                out = resp("200 OK", IDS_BYTES)
            elif path in ITEMS:
                out = resp("200 OK", ITEMS[path])
            else:
                out = resp("404 Not Found", b"{}")
            writer.write(out)
            await writer.drain()
            if b"connection: close" in head.lower():
                return
    except (ConnectionResetError, BrokenPipeError):
        return
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def main():
    ctx = None
    if TLS:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.path.join(HERE, "server.pem"), os.path.join(HERE, "server.key"))
        ctx.set_alpn_protocols(["http/1.1"])
    server = await asyncio.start_server(handle, "127.0.0.1", PORT, ssl=ctx, backlog=4096)
    print("ready", PORT, flush=True)
    async with server:
        await server.serve_forever()


asyncio.run(main())
