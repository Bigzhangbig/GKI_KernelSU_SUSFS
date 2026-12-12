#!/usr/bin/env python3
"""用 -shell-serial 把内核串口 console 暴露到 TCP，抓早期启动日志。

用法: emu_serial.py <kernel_path> [seconds]
"""
import socket
import subprocess
import sys
import time

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'
LOG = '/tmp/emu_serial.log'
PORT = 4444


def main():
    kernel = sys.argv[1]
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    args = [EMU, AVD, '-no-snapshot-load', '-no-window', '-no-audio',
            '-kernel', kernel, '-shell-serial', f'tcp::{PORT},server,nowait']
    print('CMD:', ' '.join(args), flush=True)
    out = open(LOG, 'w')
    proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT)

    buf = open(LOG + '.console', 'wb')
    deadline = time.time() + secs
    sock = None
    while time.time() < deadline:
        if sock is None:
            try:
                sock = socket.create_connection(('127.0.0.1', PORT), timeout=2)
                sock.settimeout(1.0)
                print('=== console connected ===', flush=True)
            except OSError:
                sock = None
                if proc.poll() is not None:
                    print('=== emulator exited early ===', flush=True)
                    break
                time.sleep(1)
                continue
        try:
            data = sock.recv(8192)
            if not data:
                print('=== console closed ===', flush=True)
                break
            buf.write(data)
            buf.flush()
        except socket.timeout:
            continue
        except OSError:
            break

    if sock:
        sock.close()
    buf.close()
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    out.close()
    print(f'=== console log: {LOG}.console ===', flush=True)


if __name__ == '__main__':
    main()
