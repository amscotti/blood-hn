# Benchmarks

This directory holds the harness used to compare the release build of blood-hn with unmodified hn-node on Bun and with the Node 24 compatible copy. All numbers below are from 24 Dec 2026 on one Linux box, 500 stories per run, release binaries.

## What is measured

- `mock_tls.py` is a local HTTPS stand-in for the Hacker News API. It serves TLS 1.3 with ALPN `http/1.1`, keeps connections alive, and delays every response by `MOCK_LATENCY_MS`. `/__stats` reports accepted connections and requests, and `/__reset` clears those counters.
- The listen backlog is 4096. An earlier mock used asyncio's default backlog of 100. With that backlog, every client that opened 256 or more connections landed near 1.15 s, which was a server artifact from dropped SYNs and the 1 s retransmit. Those results are discarded.
- `measure_inner.py` is exec'd inside the same bwrap sandbox as the client. It `wait4`s the client itself and prints `inner_rusage`. Timing the bwrap process reports the wrapper's CPU and RSS, which were about 1.4 ms and 22 MB for every client, so those columns are not used.
- `bench_tls.py mock N 40 SEED` and `bench_tls.py live N` run the sides in a shuffled order each round. A mock run counts as a hit only if the mock served at least 500 requests and the client printed 500 stories and exited 0. Live runs count as a success with exit 0 and 500 stories.
- "Median" below is the median over all runs, including failed runs at their full wall time, unless it says "median of successes". p90 is linearly interpolated.
- Live traffic from this box goes through an egress proxy: TCP connect to hacker-news.firebaseio.com takes under 1 ms to 198.18.128.2. Live results describe this path, not a direct internet connection. Retries are counted from blood-hn's own `--profile` output (`retries_top`, `retries_story`). "Requests per run" is 1 topstories + stories printed + warm-up requests sent + retries; the HTTP library can also resend a dropped connection once on its own, which this count does not include.

The harness starts the mock itself, waits until `/__stats` answers, and kills it on exit. Put the test certificate and key next to `mock_tls.py`, and point the clients at a CA bundle that includes that certificate. Do not commit private keys.

Environment overrides: `BENCH_TLS_DIR`, `BENCH_BLOOD_BIN`, `BENCH_NODE_BENCH`, `BENCH_NODE_ORIG`, `BENCH_NODE_COMPAT`, `BENCH_OUT_DIR`.

## Starting point: the baseline binary before any change

Two earlier live batches of 12 rounds each, baseline blood-hn (no retries, default 64):

| side | batch 1 full | batch 1 median of successes | batch 2 full | batch 2 median of successes | pooled full | pooled median of successes | pooled median, all runs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| blood -c 64 | 11/12 | 511.9 ms | 10/12 | 580.8 ms | 21/24 | 535.3 ms | 569.5 ms |
| blood -c 128 | 9/12 | 396.4 ms | 11/12 | 490.6 ms | 20/24 | 437.3 ms | 457.2 ms |
| blood -c 256 | 9/12 | 387.0 ms | 10/12 | 415.7 ms | 19/24 | 407.5 ms | 429.7 ms |
| blood -c 500 | 9/12 | 489.1 ms | 7/12 | 715.6 ms | 16/24 | 551.7 ms | 725.9 ms |
| bun | 8/12 | 382.4 ms | 12/12 | 386.0 ms | 20/24 | 386.0 ms | 426.9 ms |
| node 24 unbounded | 9/12 | 1041.7 ms | 6/12 | 1137.5 ms | 15/24 | 1085.0 ms | 1199.2 ms |
| node 24 -c 64 | 10/12 | 841.3 ms | 10/12 | 768.0 ms | 20/24 | 784.4 ms | 841.3 ms |

An earlier version of this file recommended keeping 64 because 256 completed 9 of 12 in one batch. Pooled over both batches, 128 and 256 are not clearly less reliable than 64 (20/24 and 19/24 against 21/24), and they are faster. That recommendation is withdrawn.

## Where the local time goes

Local TLS mock, 40 ms response latency, 12 runs, baseline binary. The same mock served over plain HTTP (`MOCK_TLS=0`) isolates TLS cost. `perf` is not installed on this box.

| side | TLS wall | TLS CPU | plain wall | plain CPU | CPU attributed to TLS |
| --- | --- | --- | --- | --- | --- |
| blood -c 64 | 425.7 ms | 47.5 ms | 400.0 ms | 16.4 ms | ~31 ms |
| blood -c 128 | 286.2 ms | 68.1 ms | 240.2 ms | 18.7 ms | ~49 ms |
| blood -c 256 | 252.7 ms | 114.3 ms | 166.0 ms | 21.2 ms | ~93 ms |
| blood -c 500 | 302.9 ms | 201.4 ms | 137.1 ms | 27.0 ms | ~174 ms |
| bun | 319.8 ms | 183.6 ms | 208.6 ms | 89.1 ms | ~95 ms |

Locally, CPU is not a small fraction of wall time: at -c 256 Blood uses about 114 ms of CPU in a 253 ms run, and most of that CPU is TLS. Blood's TLS client parses TLS 1.3 session tickets and does not cache them, so every new connection pays a full handshake. That is library code and was not changed.

## Experiments

Each experiment ran interleaved rounds against the baseline at the same concurrency. Warm-up is experiment A, bounded retry is B, concurrency is C.

### A. Connection warm-up

Warm-up forks N `/v0/maxitem.json` requests on the same `http.Client` while topstories loads. Dials stayed equal to the concurrency and reuses rose by N, so the forked task shares the reactor and pool. Each warm-up request is one extra request.

Mock, 40 ms latency, no handshake delay, 12 runs. Medians: baseline c64 429.4; warm-up 0/8/16/32/64 at c64: 425.2 / 451.4 / 449.5 / 447.9 / 489.6. At c256: warm-up 0/8/16/32/64 gave 252.3 / 309.8 / 307.1 / 309.4 / 321.5. The warm-up-0 side at c256 used the forked path, which itself cost time, so `--warmup 0` keeps the original sequential path.

Mock with 20 ms one-way delay on every round trip, item fetch not waiting for warm-up ("nojoin"), 12 runs: baseline c128 443.7; nojoin w16/w32/w64 475.9 / 467.9 / 413.3; baseline c256 404.9; nojoin w16/w32/w64 454.3 / 453.9 / 427.8. Joining warm-up before the item fetch was slower in every case.

Live, 12 rounds, nojoin: c128 467.8, w32 425.3, w64 525.6, w128 343.8; c256 481.3, w32 427.0, w64 407.7, w128 385.5. c128 with warm-up 128 had the best median of that batch, so warm-up was rechecked in the tuning round below.

### B. Bounded retry

Clean mock, 12 runs: baseline c64 425.4, retry off 426.3, retry 1 425.9, retry 1 with 2000 ms connect timeout 426.8; baseline c256 251.3, 248.7, 252.0, 252.6. No measurable healthy-path cost.

Three item connections stalled (TCP front end), 12 runs: baseline c64 and c256 0/12 full, about 10.07 s, 497 stories. Retry 1 or 2 with a 2000 ms first connect timeout: 12/12, about 2113-2119 ms. Retry with a 10 s connect timeout: 12/12 but about 10.12 s.

Three item connections dropped during the handshake, 12 runs: baseline 0/12 full, 497 stories. Retry variants 12/12, c64 about 471 ms, c256 about 305-309 ms.

### C. Concurrency, with retry in place

Mock, 12 runs: baseline c64 426.6; retry c64 426.5, c96 350.6, c128 285.3, c192 269.1, c256 249.5.

Live, 24 rounds (liveC), every Blood side 24/24: baseline c64 median 534.3, p90 724.0; retry c64 538.1 / 1841.3; c96 456.1 / 547.7; c128 448.6 / 2188.6; c192 421.4 / 2195.7; c256 414.5 / 1742.0. Slow runs cluster near 2.2 s: the 2000 ms first-attempt connect timeout fires and the retry succeeds.

## Tuning round

### First-attempt connect timeout

Live, 24 interleaved rounds, retries 1, retry connect timeout 10 s:

| setting | full | median | p90 | max | runs with a retry | story retries |
| --- | --- | --- | --- | --- | --- | --- |
| c128, 500 ms | 24/24 | 488.8 ms | 1823.7 ms | 4306.7 ms | 8/24 | 1182 |
| c128, 750 ms | 24/24 | 800.6 ms | 1461.0 ms | 1993.2 ms | 10/24 | 191 |
| c128, 1000 ms | 24/24 | 448.4 ms | 1197.6 ms | 1218.8 ms | 6/24 | 88 |
| c128, 2000 ms | 24/24 | 438.1 ms | 609.9 ms | 2275.9 ms | 3/24 | 76 |
| c256, 500 ms | 23/24 | 573.7 ms | 712.2 ms | 10532.6 ms | 5/23 | 152 |
| c256, 750 ms | 24/24 | 948.2 ms | 1388.8 ms | 2626.0 ms | 14/24 | 589 |
| c256, 1000 ms | 24/24 | 540.0 ms | 1344.2 ms | 2503.7 ms | 8/24 | 149 |
| c256, 2000 ms | 24/24 | 429.1 ms | 2194.3 ms | 2230.5 ms | 5/24 | 135 |
| bun | 18/24 | 511.9 ms | 10152.7 ms | 10165.7 ms | - | - |

The c256 500 ms failure was a topstories connect timeout on both attempts, 0 stories, 10.5 s.

Local slow-link test, TCP front end adding 125 ms each way (about 250 ms per round trip), mock response latency 0, 12 runs:

| setting | median | runs with a retry | story retries, total |
| --- | --- | --- | --- |
| c128, 500 ms | 2351.1 ms | 12/12 | 4452 |
| c128, 750 ms | 2350.6 ms | 12/12 | 4439 |
| c128, 1000 ms | 2353.5 ms | 12/12 | 2902 |
| c128, 2000 ms | 2337.6 ms | 0/12 | 0 |
| c256, 500 ms | 1889.3 ms | 12/12 | 2916 |
| c256, 750 ms | 1896.4 ms | 12/12 | 2897 |
| c256, 1000 ms | 1877.3 ms | 0/12 | 0 |
| c256, 2000 ms | 1878.8 ms | 0/12 | 0 |

Shorter first-attempt timeouts caused more retries live and needless retries on a slower handshake, and none beat 2000 ms on the median. The first-attempt connect timeout stays 2000 ms. Retrying a stalled connection sooner would remove the ~2.2 s slow runs, but not without these costs; that trade is left as is.

### Warm-up, with retries on and 2000 ms connect timeout

Live, 24 interleaved rounds in one batch:

| setting | full | median | p90 | max | runs with a retry | runs held ~10 s by warm-up | median requests per run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| c128, no warm-up | 24/24 | 448.4 ms | 646.8 ms | 2221.6 ms | 3/24 | 0 | 501 |
| c128, warm-up 128 | 24/24 | 435.0 ms | 10031.1 ms | 10042.0 ms | 1/24 | 6 | 629 |
| c256, no warm-up | 24/24 | 424.3 ms | 2181.8 ms | 2269.2 ms | 4/24 | 0 | 501 |
| c256, warm-up 128 | 24/24 | 429.7 ms | 7346.4 ms | 10043.0 ms | 4/24 | 6 | 629 |
| c256, warm-up 64 | 24/24 | 1177.7 ms | 10035.1 ms | 10040.3 ms | 10/24 | 7 | 565 |
| old blood -c 64 | 20/24 | 554.4 ms | 10158.2 ms | 10180.4 ms | - | - | - |
| bun | 19/24 | 452.4 ms | 10155.8 ms | 11461.5 ms | - | - | - |

Warm-up stays off by default. Its medians were within about 13 ms of the same concurrency without warm-up (435.0 vs 448.4 at c128, 429.7 vs 424.3 at c256), and c256 with warm-up 64 had a median of 1177.7 ms. Every warm-up setting had 6 or 7 runs where the profile total was about 10 s while the ids and item phases were short: the run waits for the warm-up task, whose requests use the 10 s timeout, and the scope joins it at exit. Warm-up also sends 64 or 128 extra requests per run (629 vs 501 requests median). The liveA result of 343.8 ms for c128 with warm-up 128 did not repeat.

Small runs: the warm-up count is capped at min(requested, stories, concurrency). Checked on the mock: `-n 5 --warmup 128` printed `warmup: requested=128 sent=5 ok=5` and the mock accepted 11 connections (5 warm-up + topstories + 5 items); `-n 100 -c 64 --warmup 128` sent 64.

### Default concurrency: 256

Pooled over the two tuning batches (tune1 at 2000 ms and tune2 without warm-up), 48 live runs each, all successful: c128 median 444.0 ms, p90 2193.5 ms, 6 runs over 1 s; c256 median 428.9 ms, p90 2197.0 ms, 12 runs over 1 s. The live medians are close, and 128 had fewer slow runs in that sample, which is not conclusive at this sample size. Locally, c256 is clearly faster on the 40 ms mock (about 250 vs 285 ms in experiment C) and on the slow-link test above (1878.8 vs 2337.6 ms at 2000 ms). The default is 256 on the local and slow-link results; `-c 128` is a reasonable alternative if fewer ~2 s runs matter more than the local and slow-link gain.

## Final comparison

Final binary: default concurrency 256, retries 1, first connect timeout 2000 ms, retry connect timeout 10 s, warm-up off. It has one bounded retry that old Blood, Bun and Node do not have; that retry is why its failed-connection runs finish instead of failing, and why some of its runs take about 2.2 s.

Local TLS mock, 40 ms latency, 12 interleaved rounds, all 12/12:

| side | median | p90 | max | client CPU median |
| --- | --- | --- | --- | --- |
| new blood (default) | 246.4 ms | 248.2 ms | 276.7 ms | 108.8 ms |
| old blood -c 64 | 426.1 ms | 438.4 ms | 448.3 ms | 42.0 ms |
| bun | 309.4 ms | 320.3 ms | 343.0 ms | 181.1 ms |
| node 24 | 873.7 ms | 899.0 ms | 944.0 ms | 921.4 ms |

Live, 24 interleaved rounds with 2 s pauses (final2-live):

| side | full | median, all runs | median of successes | p90 | max |
| --- | --- | --- | --- | --- | --- |
| new blood (default) | 24/24 | 603.0 ms | 603.0 ms | 2206.2 ms | 3105.4 ms |
| old blood -c 64 | 19/24 | 574.4 ms | 539.5 ms | 10158.6 ms | 10193.8 ms |
| bun | 18/24 | 444.9 ms | 371.4 ms | 10162.3 ms | 10552.6 ms |
| node 24 | 17/24 | 2853.4 ms | 1019.2 ms | 10708.9 ms | 10759.7 ms |

Live, new Blood completed every run, but Bun had the lower median (444.9 ms over all runs, 371.4 ms on its 18 successes), and old Blood's median over all runs was 574.4 ms. New Blood retried in 8 of 24 runs (168 story retries), and 9 of its runs took between 1.8 and 3.2 s, which pulls its median up. Its 16 runs without a retry had a median of 422.0 ms. Failures of old Blood were connect timeouts with 491-497 stories; Bun and Node failures were ~10 s timeouts with 0 stories. Paired by round, new Blood was faster than old Blood in 13/24 rounds, than Bun in 9/24, and than Node in 18/24.

An earlier live batch with the same defaults but the binary before the retry counters and warm-up cap (final-live, 24 rounds): new blood 24/24, median 726.0 ms, p90 2216.7 ms, max 5165.1 ms; old blood -c 64 20/24, median 568.8 ms; bun 19/24, median 494.0 ms; node 24 13/24, median 3216.1 ms. Its local mock batch: new blood 248.2, old blood 424.6, bun 309.7, node 24 878.0 ms.

Pooled over both final live batches, 48 runs each: new blood 48/48, median 603.0 ms, p90 2256.2 ms; old blood -c 64 39/48, median 574.4 ms; bun 37/48, median 477.0 ms; node 24 30/48, median 2853.4 ms. The live result varies a lot between batches with the same settings (new blood median 726.0, 603.0, and 424.3 for c256 without warm-up in tune2), so the live medians should be read as ranges, not precise rankings.

## Summary of changes

Kept:
- Default concurrency 256 instead of 64.
- One retry for topstories and story requests that fail with a connect timeout, connect or transport error, dropped TLS handshake, or truncated reply. First attempt connect timeout 2000 ms, retry attempt 10 s.
- `--warmup N` as an opt-in experiment, capped at the stories requested and the concurrency, joined after the item fetch, off by default.
- Retry counters in `--profile`.

Rejected:
- Warm-up by default: no clear median gain, ~10 s tails, 64-128 extra requests.
- First-attempt connect timeouts of 500, 750 or 1000 ms: more retries, worse live medians, needless retries on a slower link.
- Keeping the default at 64: withdrawn, see the starting-point table.
- TLS session resumption and HTTP/2: library limits, not changed.

## Correctness

Title links, control-character stripping, partial-failure reporting, and the `-n` default of 5 are unchanged. TLS verification stays on. Nothing is cached between runs. No story is dropped: a story that fails after its retry is reported as a warning. Tests cover ordering, the concurrency connection cap, bounded retries, preserved order after retries, reported failures, a topstories retry, and an ignored warm-up failure.
