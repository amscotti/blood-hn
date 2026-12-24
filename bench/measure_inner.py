#!/usr/bin/env python3
"""Run one command and report its own rusage. Intended to be exec'd inside bwrap."""
import os, subprocess, sys

def main():
    cmd = sys.argv[1:]
    if not cmd:
        sys.exit(2)
    p = subprocess.Popen(cmd)
    out_box, err_box = [], []
    # The client inherits stdout/stderr. Do not capture them here; the caller
    # captures the sandbox output. wait4 on the client pid.
    _, status, ru = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    # Print rusage on stderr with a stable prefix so the harness can parse it.
    sys.stderr.write(
        "inner_rusage user_ms=%.2f sys_ms=%.2f cpu_ms=%.2f maxrss_kb=%d exit=%d\n"
        % (ru.ru_utime * 1000, ru.ru_stime * 1000, (ru.ru_utime + ru.ru_stime) * 1000, ru.ru_maxrss, p.returncode)
    )
    sys.exit(p.returncode)

if __name__ == "__main__":
    main()
