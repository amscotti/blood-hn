# blood-hn

A Blood (v0.0.21) port of Anthony Scotti's Hacker News CLI (amscotti/hn-node, amscotti/hn-top, amscotti/hacker_news).

Fetches up to 500 top stories concurrently from the Hacker News Firebase API over HTTPS (HTTP/1.1 + TLS 1.3 with system CA verification), formats them using hn-node's color palette, wraps each title in a clickable OSC 8 terminal hyperlink to the story's URL (falling back to the HN discussion URL when a story has no URL), and strips terminal control characters from untrusted text.

`-c` / `--concurrency` sets both `execute_all`'s `max_in_flight` and the reactor's `max_conns_per_host`, and sizes the idle pool to the same number. The default is 64. Leaving `max_conns_per_host` at 0 makes `execute_all` apply its own default of 64 connections per host, so a higher `-c` would not open more connections.

## Build and run

Requires Blood 0.0.21+ and Clang 16+ on Linux/macOS:

```sh
blood pkg lock
blood check
blood test
blood build --release blood_hn.main -o ./blood-hn

# normal machine with direct internet access
./blood-hn -n 500
./blood-hn -n 500 -c 256 -u --profile
```

On a machine whose DNS answers with an address in an RFC 6890 special-use range, Blood's client refuses the connection unless `--allow-private-ips` is passed. TLS certificate verification stays on. This sandbox resolves hacker-news.firebaseio.com to 198.18.128.2, so runs here used that flag.

## Benchmarks

See [BENCHMARKS.md](BENCHMARKS.md). The default concurrency stays 64. A local TLS mock with a listen backlog of 100 made high connection counts look slow; with backlog 4096, `-c 256` is the fastest local Blood setting. Live, higher concurrency is faster only on runs that complete, and it fails more often than the default.
