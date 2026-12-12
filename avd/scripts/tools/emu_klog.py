#!/usr/bin/env python3
"""有头启动 AVD，用 pty 让 -show-kernel 生效，抓内核启动日志。

用法: emu_klog.py <kernel_path> [seconds]
"""
import os
import pty
import select
import subprocess
import sys

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'
LOG = '/tmp/emu_kernel.log'


def main():
    kernel = sys.argv[1]
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 90
    headless = '--window' not in sys.argv
    args = [EMU, AVD, '-no-snapshot-load', '-no-audio',
            '-show-kernel', '-kernel', kernel]
    if headless:
        args.insert(3, '-no-window')
    print('CMD:', ' '.join(args), flush=True)

    master, slave = pty.openpty()
    proc = subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave,
                            close_fds=True)
    os.close(slave)

    buf = bytearray()
    import time
    deadline = time.time() + secs
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        r, _, _ = select.select([master], [], [], 1.0)
        if master in r:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    while True:
        r, _, _ = select.select([master], [], [], 0.3)
        if master not in r:
            break
        try:
            chunk = os.read(master, 65536)
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
    try:
        os.close(master)
    except OSError:
        pass

    with open(LOG, 'wb') as f:
        f.write(buf)
    print(f'=== log saved: {LOG} ({len(buf)} bytes) ===', flush=True)


if __name__ == '__main__':
    main()
