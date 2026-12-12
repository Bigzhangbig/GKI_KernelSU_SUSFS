#!/usr/bin/env python3
"""有头模式启动 AVD 并验证新内核：窗口可见 + boot complete + 图形栈 + KSU。

用法: emu_headed_test.py <kernel_path> [max_wait_secs]
证据输出: /tmp/headed-test/（截图、内核日志、验证结果）
"""
import os
import subprocess
import sys
import time

EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'
OUT = '/tmp/headed-test'


def sh(cmd, timeout=60):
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
    max_wait = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    os.makedirs(OUT, exist_ok=True)
    log = open(f'{OUT}/emulator.log', 'w')
    # 有头：不带 -no-window；-show-kernel 需要 pty，这里用 -shell-serial 抓内核日志
    args = [EMU, AVD, '-no-snapshot-load', '-no-audio', '-kernel', kernel,
            '-shell-serial', f'file:{OUT}/kernel-console.log']
    print('CMD:', ' '.join(args), flush=True)
    proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)

    t0 = time.time()
    online_at = None
    boot_at = None
    while time.time() - t0 < max_wait:
        if proc.poll() is not None:
            print(f'=== emulator 提前退出 code={proc.returncode} ===', flush=True)
            break
        if online_at is None and adb_online():
            online_at = int(time.time() - t0)
            print(f'=== adb online @ {online_at}s ===', flush=True)
        if online_at is not None:
            bc = sh('adb shell getprop sys.boot_completed')
            if bc == '1':
                boot_at = int(time.time() - t0)
                print(f'=== boot_completed @ {boot_at}s ===', flush=True)
                break
        time.sleep(3)

    results = {'adb_online_s': online_at, 'boot_completed_s': boot_at}
    if boot_at is not None:
        time.sleep(8)  # 等桌面稳定
        checks = {
            'uname': 'adb shell uname -r',
            'goldfish_nodes': 'adb shell ls /dev/goldfish_pipe_dprctd /dev/goldfish_sync /dev/goldfish_address_space',
            'surfaceflinger': 'adb shell pidof surfaceflinger',
            'bootanim_stopped': 'adb shell getprop init.svc.bootanim',
            'su_id': 'adb shell su -c id',
            'ksu_version': 'adb shell su -c "cat /proc/kallsyms | grep -c ksu" 2>/dev/null || adb shell su -c "dmesg | grep -i kernelsu | head -3"',
            'drm': 'adb shell ls /sys/class/drm/',
            'selinux': 'adb shell getenforce',
        }
        for name, cmd in checks.items():
            results[name] = sh(cmd)
            print(f'--- {name}: {results[name]}', flush=True)
        sh(f'adb exec-out screencap -p > {OUT}/desktop.png')
        print(f'=== screenshot: {OUT}/desktop.png ===', flush=True)
    else:
        sh(f'adb exec-out screencap -p > {OUT}/fail-state.png')

    with open(f'{OUT}/results.txt', 'w') as f:
        for k, v in results.items():
            f.write(f'{k}: {v}\n')
    print('=== 保持模拟器运行 20s 观察稳定性 ===', flush=True)
    time.sleep(20)
    if proc.poll() is not None:
        print(f'=== 模拟器在观察期退出 code={proc.returncode} ===', flush=True)
        results['stable'] = False
    else:
        results['stable'] = True
        print('=== 观察期结束，模拟器仍在运行 ===', flush=True)
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()
    ok = boot_at is not None and results.get('surfaceflinger') and results.get('stable')
    print(f'=== VERDICT: {"PASS" if ok else "FAIL"} ===', flush=True)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()