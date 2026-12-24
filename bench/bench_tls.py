#!/usr/bin/env python3
"""Interleaved benchmark harness. Starts the TLS mock itself, times each client
via os.wait4 on the bwrap child, and records whether the mock actually served
the requests. Writes a JSON result file."""
import json, os, random, statistics, subprocess, sys, time, signal, urllib.request, ssl

TLS = os.environ.get("BENCH_TLS_DIR", os.path.dirname(os.path.abspath(__file__)))
BLOOD = os.environ.get("BENCH_BLOOD_BIN", "/workspace/scratch/blood-hn/build-ws/blood-hn-bin")
NODE_BENCH = os.environ.get("BENCH_NODE_BENCH", "/workspace/scratch/blood-hn/node-bench")
NODE_ORIG = os.environ.get("BENCH_NODE_ORIG", "/workspace/scratch/blood-hn/node-original")
NODE_COMPAT = os.environ.get("BENCH_NODE_COMPAT", "/workspace/scratch/blood-hn/node-compat")
OUT_DIR = os.environ.get("BENCH_OUT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
os.makedirs(OUT_DIR, exist_ok=True)

def bwrap_cmd(bindings, env):
    cmd = [
        "bwrap",
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind", "/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin",
        "--ro-bind", "/etc", "/etc",
        "--ro-bind", f"{TLS}/ca-bundle.pem", "/etc/ssl/certs/ca-certificates.crt",
        "--ro-bind", f"{TLS}/measure_inner.py", "/opt/measure_inner.py",
        "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev",
        "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--clearenv",
        "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
        "--setenv", "HOME", "/tmp",
        "--setenv", "NODE_EXTRA_CA_CERTS", "/opt/tls/ca.pem",
        "--setenv", "FORCE_COLOR", "3",
    ]
    for src, dst in bindings:
        cmd += ["--ro-bind", src, dst]
    for k, v in env.items():
        cmd += ["--setenv", k, v]
    return cmd

def run_wait4(cmd):
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate()
    _, status, ru = os.wait4(p.pid, 0)
    t1 = time.perf_counter()
    # communicate already reaped the child; wait4 on a reaped pid fails.
    # Use the process timing from perf_counter only if wait4 cannot. Prefer
    # measuring the already-exited child via /proc? It is reaped.
    p.returncode = p.returncode
    return out, err, t0, t1, p.returncode, ru

# os.wait4 cannot be called after communicate() reaps. Measure with wait4 directly.
def run_wait4_direct(cmd):
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out_buf, err_buf = [], []
    import threading
    def drain(s, b):
        b.append(s.read()); s.close()
    th1 = threading.Thread(target=drain, args=(p.stdout, out_buf))
    th2 = threading.Thread(target=drain, args=(p.stderr, err_buf))
    th1.start(); th2.start()
    _, status, ru = os.wait4(p.pid, 0)
    th1.join(); th2.join()
    t1 = time.perf_counter()
    p.returncode = os.waitstatus_to_exitcode(status)
    out, err = out_buf[0], err_buf[0]
    err_s = err.decode("utf-8", "replace")
    dials = reuses = None
    for tok in err_s.replace("\n", " ").split():
        if tok.startswith("dials="):
            try: dials = int(tok.split("=", 1)[1])
            except ValueError: pass
        if tok.startswith("reuses="):
            try: reuses = int(tok.split("=", 1)[1])
            except ValueError: pass
    inner = None
    for line in err_s.splitlines():
        if line.startswith("inner_rusage "):
            inner = line
    if inner is None:
        raise RuntimeError("missing inner_rusage: " + err_s[-300:])
    parts = dict(tok.split("=", 1) for tok in inner.split()[1:])
    return {
        "wall_ms": round((t1 - t0) * 1000, 2),
        "inner_user_ms": float(parts["user_ms"]),
        "inner_sys_ms": float(parts["sys_ms"]),
        "inner_cpu_ms": float(parts["cpu_ms"]),
        "inner_maxrss_kb": int(parts["maxrss_kb"]),
        "inner_exit": int(parts["exit"]),
        "user_ms": round(ru.ru_utime * 1000, 2),
        "sys_ms": round(ru.ru_stime * 1000, 2),
        "cpu_ms": round((ru.ru_utime + ru.ru_stime) * 1000, 2),
        "maxrss_kb": ru.ru_maxrss,
        "exit": p.returncode,
        "stories": out.count(b"url: "),
        "stdout_bytes": len(out),
        "stderr": err_s.strip()[:500],
        "dials": dials,
        "reuses": reuses,
    }

def stats(port, tls, reset=False):
    scheme = "https" if tls else "http"
    path = "/__reset" if reset else "/__stats"
    url = f"{scheme}://127.0.0.1:{port}{path}"
    cmd = ["curl", "-sf", "--cacert", f"{TLS}/ca.pem", url] if tls else ["curl", "-sf", url]
    out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    return json.loads(out.decode())

def wait_port(port, tls, proc, log):
    for _ in range(80):
        if proc.poll() is not None:
            raise RuntimeError("mock exited: " + open(log).read()[-500:])
        try:
            stats(port, tls)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("mock did not become ready: " + open(log).read()[-500:])

def start_mock(port, tls, latency_ms):
    log = f"/tmp/mock-{port}.log"
    env = os.environ.copy()
    # The mock is started inside its own bwrap so it shares the sandbox network
    # with the clients only if we put it in the same namespace. Easier: start
    # the mock on the host, and have the client bwrap use the host network.
    # bwrap by default keeps the host network unless --unshare-net. Our client
    # bwrap does not unshare net, so host-started mock is reachable.
    e = {k: env[k] for k in ("PATH", "HOME", "LANG", "LC_ALL") if k in env}
    e.update({
        "MOCK_PORT": str(port),
        "MOCK_TLS": "1" if tls else "0",
        "MOCK_LATENCY_MS": str(latency_ms),
    })
    f = open(log, "w")
    p = subprocess.Popen(["python3", f"{TLS}/mock_tls.py"], stdout=f, stderr=subprocess.STDOUT, env=e, start_new_session=True)
    return p, log

def loadavg():
    return open("/proc/loadavg").read().strip()

def main():
    mode = sys.argv[1]  # mock | live
    n = int(sys.argv[2])
    latency = float(sys.argv[3]) if len(sys.argv) > 3 else 40.0
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    rng = random.Random(seed)

    if mode == "mock":
        port = 18443
        tls = True
        mock, log = start_mock(port, True, latency)
        def cleanup():
            try: os.killpg(mock.pid, signal.SIGTERM)
            except ProcessLookupError: pass
        import atexit
        atexit.register(cleanup)
        wait_port(port, True, mock, log)
        base = f"https://127.0.0.1:{port}/v0"
        sides = {
            "blood_c64": bwrap_cmd([(BLOOD, "/opt/blood-hn"), (TLS, "/opt/tls")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "64", "--base-url", base, "--allow-private-ips", "--profile"],
            "blood_c128": bwrap_cmd([(BLOOD, "/opt/blood-hn"), (TLS, "/opt/tls")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "128", "--base-url", base, "--allow-private-ips", "--profile"],
            "blood_c256": bwrap_cmd([(BLOOD, "/opt/blood-hn"), (TLS, "/opt/tls")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "256", "--base-url", base, "--allow-private-ips", "--profile"],
            "blood_c500": bwrap_cmd([(BLOOD, "/opt/blood-hn"), (TLS, "/opt/tls")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "500", "--base-url", base, "--allow-private-ips", "--profile"],
            "bun_unmod": bwrap_cmd([(NODE_BENCH, "/opt/node-bench"), (TLS, "/opt/tls")], {"HN_BASE_URL": base}) + ["--", "python3", "/opt/measure_inner.py", "bun", "/opt/node-bench/index.js", "-n", "500"],
            "node_unb": bwrap_cmd([(NODE_BENCH, "/opt/node-bench"), (TLS, "/opt/tls")], {"HN_BASE_URL": base, "HN_CONCURRENCY": "0"}) + ["--", "python3", "/opt/measure_inner.py", "node", "/opt/node-bench/index.js", "-n", "500"],
            "node_c64": bwrap_cmd([(NODE_BENCH, "/opt/node-bench"), (TLS, "/opt/tls")], {"HN_BASE_URL": base, "HN_CONCURRENCY": "64"}) + ["--", "python3", "/opt/measure_inner.py", "node", "/opt/node-bench/index.js", "-n", "500"],
        }
        # bwrap_cmd returns a list that already contains the environment. The
        # client executable path is not bound if we only pass --. Bindings are
        # included. Good.
    elif mode == "live":
        port = None
        tls = True
        sides = {
            "blood_c64": bwrap_cmd([(BLOOD, "/opt/blood-hn")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "64", "--allow-private-ips", "--profile"],
            "blood_c128": bwrap_cmd([(BLOOD, "/opt/blood-hn")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "128", "--allow-private-ips", "--profile"],
            "blood_c256": bwrap_cmd([(BLOOD, "/opt/blood-hn")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "256", "--allow-private-ips", "--profile"],
            "blood_c500": bwrap_cmd([(BLOOD, "/opt/blood-hn")], {}) + ["--", "python3", "/opt/measure_inner.py", "/opt/blood-hn", "-n", "500", "-c", "500", "--allow-private-ips", "--profile"],
            "bun_unmod": bwrap_cmd([(NODE_ORIG, "/opt/node-original")], {}) + ["--", "python3", "/opt/measure_inner.py", "bun", "/opt/node-original/index.js", "-n", "500"],
            "node_unb": bwrap_cmd([(NODE_COMPAT, "/opt/node-compat")], {}) + ["--", "python3", "/opt/measure_inner.py", "node", "/opt/node-compat/index.js", "-n", "500"],
            "node_c64": bwrap_cmd([(NODE_BENCH, "/opt/node-bench")], {"HN_CONCURRENCY": "64"}) + ["--", "python3", "/opt/measure_inner.py", "node", "/opt/node-bench/index.js", "-n", "500"],
        }
        mock = None
    else:
        raise SystemExit("mode must be mock or live")

    names = list(sides)
    results = {k: [] for k in names}
    print(f"start mode={mode} runs={n} latency={latency} load={loadavg()}", flush=True)
    for i in range(n):
        order = names[:]
        rng.shuffle(order)
        for name in order:
            if mode == "mock":
                stats(port, True, reset=True)
                before = stats(port, True)
            else:
                before = None
            res = run_wait4_direct(sides[name])
            if mode == "mock":
                after = stats(port, True)
                res["mock_before"] = before
                res["mock_after"] = after
                res["mock_reqs"] = after.get("reqs", 0) - before.get("reqs", 0)
                res["mock_conns"] = after.get("conns", 0) - before.get("conns", 0)
                res["hit_mock"] = res["mock_reqs"] >= 500 and res["stories"] == 500 and res["exit"] == 0
            else:
                res["hit_mock"] = res["stories"] == 500 and res["exit"] == 0
            res["load"] = loadavg()
            res["round"] = i + 1
            results[name].append(res)
            extra = ""
            if mode == "mock":
                extra = f" mock_reqs={res['mock_reqs']} conns={res['mock_conns']} hit={res['hit_mock']}"
            print(f"{mode} r{i+1} {name:12s} wall={res['wall_ms']:7.1f}ms cpu={res['cpu_ms']:6.1f}ms rss={res['maxrss_kb']:6d}KB stories={res['stories']} exit={res['exit']} dials={res['dials']} reuses={res['reuses']}{extra} load={res['load']}", flush=True)
            if mode == "live":
                time.sleep(2)
        if mode == "live":
            time.sleep(1)

    if mode == "mock":
        try:
            os.killpg(mock.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        mock.wait(timeout=5)

    out_path = f"{OUT_DIR}/{mode}-results.json"
    with open(out_path, "w") as f:
        json.dump({"mode": mode, "runs": n, "latency_ms": latency, "seed": seed, "results": results, "load_end": loadavg()}, f, indent=2)
    print(f"wrote {out_path} load={loadavg()}", flush=True)

if __name__ == "__main__":
    main()
