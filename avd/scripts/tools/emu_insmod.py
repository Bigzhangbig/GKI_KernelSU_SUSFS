#!/usr/bin/env python3
"""启动 AVD（goldfish 作模块的内核），adb 起来后手动 insmod 三个驱动并观察结果。

用法: emu_insmod.py <kernel_path> <ko_dir>
"""
import subprocess
import sys
import time

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'
LOG = '/tmp/emu_insmod.log'
KOS = ('goldfish_pipe.ko', 'goldfish_sync.ko', 'goldfish_address_space.ko')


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
    kernel, kodir = sys.argv[1], sys.argv[2]
    log = open(LOG, 'w')
    args = [EMU, AVD, '-no-snapshot-load', '-no-window', '-no-audio', '-kernel', kernel]
    print('CMD:', ' '.join(args), flush=True)
    proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)

    t0 = time.time()
    while time.time() - t0 < 200:
        if proc.poll() is not None:
            print('=== emulator exited early ===', flush=True)
            break
        if adb_online():
            print(f'=== adb online at {int(time.time()-t0)}s ===', flush=True)
            break
        time.sleep(3)
    else:
        print('=== adb never came online ===', flush=True)

    print('=== /proc/version ===')
    print(sh('adb shell cat /proc/version'))

    print('=== 推送模块 ===')
    for ko in KOS:
        print(sh(f'adb push {kodir}/{ko} /data/local/tmp/{ko}'))

    print('=== dmesg 基线（goldfish 相关）===')
    print(sh('adb shell su -c "dmesg | grep -iE \\"goldfish|address.space\\" | tail -10"') or '(none)')

    for ko in KOS:
        print(f'=== insmod {ko} ===')
        out = sh(f'adb shell su -c "insmod /data/local/tmp/{ko}; echo rc=\\$?; dmesg | tail -25"')
        print(out or '(no output)')

    print('=== /dev 节点 ===')
    print(sh('adb shell ls -l /dev/ | grep -i goldfish') or '(none)')
    print('=== /sys/class/misc ===')
    print(sh('adb shell ls /sys/class/misc/ | grep -i goldfish') or '(none)')

    print('=== 重启 surfaceflinger ===')
    print(sh('adb shell su -c "setprop ctl.restart surfaceflinger"'))
    for _ in range(12):
        time.sleep(5)
        bc = sh('adb shell getprop sys.boot_completed')
        sf = sh('adb shell pidof surfaceflinger')
        print(f'  t+{_*5}s boot_completed={bc!r} surfaceflinger_pid={sf!r}', flush=True)
        if bc == '1':
            break

    print('=== logcat surfaceflinger / EGL ===')
    print(sh('adb shell su -c "logcat -d -b all | grep -iE \\"surfaceflinger|goldfish_pipe|EGLConfig|Fatal signal\\" | tail -25"') or '(none)')

    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()
    print('=== emulator terminated ===')


if __name__ == '__main__':
    main()
