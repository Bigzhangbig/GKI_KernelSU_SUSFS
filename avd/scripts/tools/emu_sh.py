#!/usr/bin/env python3
"""启动 AVD（指定内核），adb 就绪后执行一组 shell 命令并打印输出。

用法: emu_sh.py <kernel_path> <cmd1> [cmd2 ...]
"""
import subprocess
import sys
import time

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'
LOG = '/tmp/emu_sh.log'


def sh(cmd, timeout=90):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return ((r.stdout or '') + (r.stderr or '')).strip()
    except subprocess.TimeoutExpired:
        return '[timeout] ' + cmd


def adb_online():
    out = sh('adb devices')
    return any(l.split()[-1] == 'device' for l in out.splitlines()[1:] if l.strip())


def main():
    kernel = sys.argv[1]
    cmds = sys.argv[2:]
    log = open(LOG, 'w')
    proc = subprocess.Popen([EMU, AVD, '-no-snapshot-load', '-no-window', '-no-audio',
                             '-kernel', kernel],
                            stdout=log, stderr=subprocess.STDOUT)
    t0 = time.time()
    online = False
    while time.time() - t0 < 180:
        if proc.poll() is not None:
            print('=== emulator exited early ===', flush=True)
            break
        if adb_online():
            online = True
            print(f'=== adb online at {int(time.time()-t0)}s ===', flush=True)
            break
        time.sleep(3)
    if not online:
        print('=== adb 未上线 ===', flush=True)
    else:
        time.sleep(4)
        for c in cmds:
            print(f'--- $ {c}', flush=True)
            print(sh(f'adb shell su -c "{c}"') or '(no output)', flush=True)
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


if __name__ == '__main__':
    main()
