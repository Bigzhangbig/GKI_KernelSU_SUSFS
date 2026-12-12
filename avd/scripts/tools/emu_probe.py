#!/usr/bin/env python3
"""启动 AVD（可指定内核），等待开机并采集 goldfish / surfaceflinger 状态。

用法: emu_probe.py [kernel_path] [--timeout=300]
"""
import subprocess
import sys
import time

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'


def sh(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or '') + (r.stderr or '')
    except subprocess.TimeoutExpired:
        return '[timeout] ' + cmd


def main():
    args_in = [a for a in sys.argv[1:] if not a.startswith('--')]
    kernel = args_in[0] if args_in else None
    limit = 300
    for a in sys.argv[1:]:
        if a.startswith('--timeout='):
            limit = int(a.split('=', 1)[1])

    args = [EMU, AVD, '-no-snapshot-load', '-no-window', '-no-audio']
    if kernel:
        args += ['-kernel', kernel]
    print('CMD:', ' '.join(args), flush=True)

    log_path = '/tmp/emu_probe.log'
    log = open(log_path, 'w')
    proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)

    booted = False
    saw_device = False
    elapsed = 0
    while elapsed < limit:
        time.sleep(5)
        elapsed += 5
        if proc.poll() is not None:
            print(f'=== emulator exited early (rc={proc.returncode}) at {elapsed}s ===', flush=True)
            break
        dev = sh('adb devices')
        online = any(l.split()[-1] == 'device' for l in dev.splitlines()[1:] if l.strip())
        if online:
            if not saw_device:
                print(f'=== adb device online at {elapsed}s ===', flush=True)
                saw_device = True
            if sh('adb shell getprop sys.boot_completed').strip() == '1':
                booted = True
                break
    print(f'=== boot_completed={booted} after {elapsed}s (device_seen={saw_device}) ===', flush=True)

    print('=== /proc/version ===')
    print(sh('adb shell cat /proc/version'))
    print('=== /dev 下 goldfish 节点 ===')
    print(sh('adb shell ls -l /dev/ | grep -i goldfish') or '(none)')
    print('=== dmesg: goldfish / pipe / sync / address space ===')
    print(sh('adb shell su -c "dmesg" 2>/dev/null | grep -iE "goldfish|address.space|sync:" | tail -40') or '(none)')
    print('=== logcat: surfaceflinger / gfxstream / EGL ===')
    print(sh('adb shell su -c "logcat -d -b all" 2>/dev/null | grep -iE "surfaceflinger|goldfish|gfxstream|EGLConfig|Fatal signal" | tail -30') or '(none)')

    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()

    if not booted:
        print('=== emulator log tail ===')
        print('\n'.join(open(log_path, errors='replace').read().splitlines()[-25:]))
    print('=== emulator terminated ===')


if __name__ == '__main__':
    main()
