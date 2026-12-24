# Benchmarks

This directory holds the harness used to compare the release build of blood-hn with unmodified hn-node on Bun and with the Node 24 compatible copy.

## What is measured

- `mock_tls.py` is a local HTTPS stand-in for the Hacker News API. It serves TLS 1.3 with ALPN `http/1.1`, keeps connections alive, and delays every response by `MOCK_LATENCY_MS`. `/__stats` reports accepted connections and requests, and `/__reset` clears those counters.
- The listen backlog is 4096. An earlier mock used asyncio's default backlog of 100. With that backlog, every client that opened 256 or more connections landed near 1.15 s, which was a server artifact from dropped SYNs and the 1 s retransmit. Those results are discarded.
- `measure_inner.py` is exec'd inside the same bwrap sandbox as the client. It `wait4`s the client itself and prints `inner_rusage`. Timing the bwrap process reports the wrapper's CPU and RSS, which were about 1.4 ms and 22 MB for every client, so those columns are not used.
- `bench_tls.py mock N 40 SEED` and `bench_tls.py live N` run the sides in a shuffled order each round. A mock run counts as a hit only if the mock served at least 500 requests and the client printed 500 stories and exited 0.

The harness starts the mock itself, waits until `/__stats` answers, and kills it on exit. Put the test certificate and key next to `mock_tls.py`, and point the clients at a CA bundle that includes that certificate. Do not commit private keys.

Environment overrides: `BENCH_TLS_DIR`, `BENCH_BLOOD_BIN`, `BENCH_NODE_BENCH`, `BENCH_NODE_ORIG`, `BENCH_NODE_COMPAT`, `BENCH_OUT_DIR`.

## Result used for the recommendation

Keep the default concurrency at 64. On the corrected local TLS mock, blood-hn at `-c 256` is the fastest Blood setting, and it is slightly faster than Bun. Live, the same higher settings are faster only on the runs that finish, and they fail more often: 9 of 12 full runs, versus 11 of 12 at the default 64. The failures are 10 s connect timeouts. Raising the default is not justified by that tradeoff.

No runtime source change is included. Decode and print stay under a few milliseconds, the topstories connection is reused, and HTTP/2 is not available on this path: the peer selected `http/1.1`, and Blood's client reactor rejects any other ALPN.
