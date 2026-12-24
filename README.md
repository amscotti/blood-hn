# blood-hn

A Blood (v0.0.21) port of Anthony Scotti's Hacker News CLI (amscotti/hn-node, amscotti/hn-top, amscotti/hacker_news).

Fetches up to 500 top stories concurrently from the Hacker News Firebase API over HTTPS (HTTP/1.1 + TLS 1.3 with system CA verification), formats them using hn-node's color palette, wraps each title in a clickable OSC 8 terminal hyperlink to the story's URL (falling back to the HN discussion URL when a story has no URL), and strips terminal control characters from untrusted text.

`-c` / `--concurrency` sets both `execute_all`'s `max_in_flight` and the reactor's `max_conns_per_host`, and sizes the idle pool to the same number. The default is 256. Leaving `max_conns_per_host` at 0 makes `execute_all` apply its own default of 64 connections per host, so a higher `-c` would not open more connections. `-c 128` is a reasonable alternative (see [BENCHMARKS.md](BENCHMARKS.md)).

## Retries

By default, a topstories or story request that fails with a connect timeout, a connect or transport error, a dropped TLS handshake, or a reply that ends before it completes is retried once (`--retries 0`, `1` or `2`). The first attempt gives up on connecting (DNS, TCP and TLS) after 2000 ms (`--connect-timeout-ms`); a retry attempt keeps the 10 s limit (`--retry-connect-timeout-ms`). The overall 10 s request timeout is unchanged. HTTP error statuses, certificate or protocol TLS failures, and JSON decode errors are not retried. A story that still fails is reported as a warning and the exit code is 1, as before.

## Connection warm-up (experimental, off by default)

`--warmup N` opens up to N connections with small `/v0/maxitem.json` requests while topstories loads, so item fetches can reuse connections that are already open. N is capped at the number of stories requested and at the concurrency, so `-n 5 --warmup 128` opens 5 warm-up connections. A failed warm-up never fails the run. Warm-up is off by default because live it added up to N extra requests without a clear median gain and produced runs near 10 s when a warm-up request stalled (see [BENCHMARKS.md](BENCHMARKS.md)).

## Build, test and run

Requires Blood 0.0.21+ and Clang 16+ (set `BLOOD_CC` if `clang` is not on `PATH`) on Linux/macOS. From a fresh clone of this repository:

```sh
blood pkg lock
blood pkg fetch
blood check
blood test
blood lint
blood build --release blood_hn.main -o ./blood-hn

# normal machine with direct internet access
./blood-hn -n 500
./blood-hn -n 500 -u --profile
./blood-hn -n 500 -c 128
```

`blood fmt` is not implemented in Blood 0.0.21.

On a machine whose DNS answers with an address in an RFC 6890 special-use range, Blood's client refuses the connection unless `--allow-private-ips` is passed. TLS certificate verification stays on. This sandbox resolves hacker-news.firebaseio.com to 198.18.128.2, so runs here used that flag.

## Benchmarks

See [BENCHMARKS.md](BENCHMARKS.md).
