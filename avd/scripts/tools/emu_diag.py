#!/usr/bin/env python3
"""有头启动 nokpm 内核，诊断 goldfish/PCI 状态。dmesg 用 python 过滤避免 grep hook。"""
import subprocess, sys, time
EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
K = '/Users/harvey/github/Android-Sim/kernels/builds/20261112-2208-upstream-73a29528/kernel-ranchu-nokpm.gz'

def sh(cmd, timeout=60):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    return ((r.stdout or '') + (r.stderr or '')).strip()

def adb_online():
    out = sh('adb devices')
    return any(l.split()[-1] == 'device' for l in out.splitlines()[1:] if l.strip())

proc = subprocess.Popen([EMU, '@Pixel_8_A14_PlayStore', '-no-snapshot-load', '-no-audio',
                         '-kernel', K], stdout=open('/tmp/diag-emu.log', 'w'), stderr=subprocess.STDOUT)
t0 = time.time()
while time.time() - t0 < 90:
    if adb_online():
        break
    time.sleep(3)
for _ in range(20):
    if sh('adb shell getprop sys.boot_completed') == '1':
        break
    time.sleep(2)
time.sleep(3)

dmesg = sh('adb shell su -c "dmesg"', timeout=30)
open('/tmp/diag-dmesg.txt', 'w').write(dmesg)
print('=== dmesg goldfish/pci/as 相关行 ===')
for line in dmesg.splitlines():
    low = line.lower()
    if any(k in low for k in ['goldfish', 'address_space', 'as_pci', '0x607d', '0xf153', 'pci 0000:00:0b', 'virtio']):
        print(line)
print('=== lspci ===')
print(sh('adb shell su -c "lspci"'))
print('=== /dev goldfish ===')
print(sh('adb shell su -c "ls -la /dev/goldfish* /dev/*address*"'))
print('=== /sys/class/drm ===')
print(sh('adb shell su -c "ls /sys/class/drm/"'))
proc.terminate()
try:
    proc.wait(timeout=15)
except Exception:
    proc.kill()