# blood-hn

A Hacker News CLI written in [Blood](https://github.com/anomalyco/blood) (`v0.0.23`), ported from Anthony Scotti's earlier implementations (`amscotti/hn-node`, `amscotti/hn-top`, `amscotti/hacker_news`).

This repository is an experiment to learn and evaluate Blood—a new, pre-alpha systems programming language featuring single-ownership memory safety without GC or lifetime annotations, explicit typed effects, capability-sandboxed packages, and mock-free testing.

## What this explores in Blood

- **Explicit effects & typed errors:** Functions declare capabilities via `needs { ... }` and errors via `fails { ... }` (`parse_args`, `fetch_top_story_ids`, `fetch_stories`, `write_stdout`).
- **Package capability sandboxing:** `package.blood` declares exact `caps` and transitive `grants` for `http` (`schedule`, `tls`, `tls.io`).
- **Single-ownership & zero-copy parsing:** Uses `std.bytes.Bytes` output buffering, span-copying terminal sanitization, and direct `std.json.decode_bytes` over `resp.bytes()`.
- **Mock-free testing & benchmarking:** Uses `service`/`layer`/`provide` with `http.Client.Stub`, `std.sys.Env.Test`, `std.sys.Stdio.Capture`, a custom `FakeStdio` layer, and an in-process loopback `http.BoundServer`—plus a `std.Tape` property test and `blood bench` microbenchmarks.

> **Note:** Blood is early pre-alpha (`0.x`) and its cryptography/TLS packages are currently unaudited. This project is for learning and experimentation.

## Features

- Fetches up to 500 top stories concurrently from the Hacker News Firebase API over HTTPS (HTTP/1.1 + TLS 1.3 with system CA verification).
- Preserves ranking order, skips deleted (`null`) items, and reports per-item failures without aborting the batch.
- Formats output using `hn-node`'s truecolor palette with clickable OSC 8 terminal hyperlinks on titles (falling back to the HN discussion URL when a story has no `http://`/`https://` URL).
- Strips ASCII C0 (`0x00..0x1F`, `0x7F`) and UTF-8 C1 (`U+0080..U+009F`) control characters from untrusted titles, authors, and URLs.
- Handles `SIGPIPE` / broken pipes cleanly when piped to tools like `head`.

## CLI options

| Option | Description |
|---|---|
| `-n, --number <N>` | Number of top stories to show (default: `5`, range: `1..=500`) |
| `-c, --concurrency <C>` | Max concurrent HTTP requests (default: `64`, must be `>= 1`) |
| `-u, --source-urls` | Show raw source URLs (also accepts `--sourceUrls`) |
| `--base-url <URL>` | Override Hacker News API base URL (cannot be empty) |
| `--allow-http` | Allow cleartext `http://` and private IPs (for local mock servers) |
| `--allow-private-ips` | Allow RFC 6890 private/proxy IPs over HTTPS (TLS still verified) |
| `--profile` | Print phase timings and connection reuse stats to stderr |
| `-h, --help` | Show help |
| `-v, --version` | Show version |

Value options accept both space-separated (`-n 10`) and `=`-joined (`-n=10`, `--number=10`) forms, and `--` ends option parsing.

`-c` / `--concurrency` sets `execute_all`'s `max_in_flight`, the reactor's `max_conns_per_host`, and the idle pool size to the same value. Leaving `max_conns_per_host` at `0` causes `execute_all` to cap connections per host at `64`, so raising it lets higher `-c` values open more connections.

## Requirements

- Blood `0.0.23` (pinned in `package.blood`)
- Clang `16+` on Linux (`x86_64` or `arm64`, glibc `2.27+`) or Xcode Command Line Tools on macOS Apple Silicon

## Build, test, and run

```sh
blood pkg fetch
blood check
blood lint
blood test
blood bench
blood build --release blood_hn.main -o ./blood-hn

# Fetch top 5 stories
./blood-hn

# Fetch all 500 stories with higher concurrency, source URLs, and timing stats
./blood-hn -n 500 -c 256 -u --profile
```

When DNS returns an address in an RFC 6890 special-use range (for example, a proxy or sandbox resolving `hacker-news.firebaseio.com` to `198.18.x.x`), Blood's HTTP client refuses the connection unless `--allow-private-ips` is passed. TLS certificate verification remains enabled.
