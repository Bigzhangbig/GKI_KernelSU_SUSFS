#!/usr/bin/env python3
"""无侵入验证新内核：以 -kernel 启动一个独立的 AVD 实例，采集证据并给出 PASS/FAIL。

用法:
    python3 emu_verify_kernel.py <kernel_path> [--timeout=300] [--headed]

约定（来自项目铁律 / MEMORY.md）:
  * 绝不覆盖当前工作版 kernel-ranchu；只通过 -kernel 临时指定待测内核。
  * 默认 -no-window 无头；--headed 带窗口；始终 -no-snapshot-load -no-audio。
  * /proc/version 是判断真实内核的唯一依据；uname -r 会被 avd_hide 伪装，仅作参考。
  * /dev/goldfish_pipe* 只读检查，绝不删除或改名。
  * 通过标准: boot_completed=1 + 进桌面 + su -c id root + goldfish 三节点 + 模块链路。
  * 所有 adb 命令都带 -s <serial> 指向本脚本启动的实例；结束时只关闭自己 Popen 的
    那个 emulator 进程，绝不触碰用户正在运行 / 其它任何实例。
  * 设备侧文本筛选一律在 Python 里用字符串判断完成，命令中不出现外部过滤工具。

产物（<TS> = 启动时的时间戳）:
    /tmp/emu_verify_<TS>.png       桌面截图
    /tmp/emu_verify_<TS>.json      机器可读结果（verdict / 各项实测值 / 耗时）
    /tmp/emu_verify_<TS>.emu.log   emulator 自身日志
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import time

# 与 emu_probe.py / emu_headed_test.py / emu_diag.py 保持一致
EMU = '/opt/homebrew/share/android-commandlinetools/emulator/emulator'
AVD = '@Pixel_8_A14_PlayStore'

# 模块侧路径（取自工作版基线: builds/20261112-2208-upstream-73a29528 的 09:33 冷启动记录）。
# 若设备上的目录布局不同，只需在下面这一处调整。
MODULES_DIR = '/data/adb/modules'
TRICKY_PROP = '/data/adb/modules/tricky_store/module.prop'
KEYBOX_XML = '/data/adb/tricky_store/keybox.xml'
TARGET_TXT = '/data/adb/tricky_store/target.txt'
HEALTH_STATE = '/data/adb/tricky_store/.health_state'  # TA Enhanced 健康状态
KSUD_BIN = '/data/adb/ksud'

GOLDFISH_NODES = (
    '/dev/goldfish_pipe_dprctd',
    '/dev/goldfish_sync',
    '/dev/goldfish_address_space',
)

# 本脚本启动实例的序列号；置好后所有 adb 命令都带 -s 指向它，避免误连别的实例。
SERIAL = None


def run(argv, timeout=60):
    """执行一条本地命令，合并 stdout/stderr 返回字符串（text 解码容错）。"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True,
                           errors='replace', timeout=timeout)
        return ((r.stdout or '') + (r.stderr or '')).strip()
    except subprocess.TimeoutExpired:
        return '[timeout] ' + ' '.join(argv)


def adb_cmd(*tail):
    base = ['adb'] if not SERIAL else ['adb', '-s', SERIAL]
    return base + list(tail)


def adb_sh(remote, timeout=60):
    """在设备上执行一条 shell 命令；remote 是设备侧看到的完整命令字符串。"""
    return run(adb_cmd('shell', remote), timeout)


def online_serials():
    """解析 adb devices，返回状态为 device 的序列号集合（纯 Python 字符串判断）。"""
    serials = set()
    for line in run(['adb', 'devices']).splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[-1] == 'device':
            serials.add(parts[0])
    return serials


def su_read(path, timeout=30):
    return adb_sh(f'su -c "cat {path}"', timeout)


def is_missing(text):
    """判断一次读取是否没拿到有效内容（文件缺失 / 被拒 / 超时）。"""
    return any(m in text for m in ('No such file', 'not found',
                                   'Permission denied', 'denied', '[timeout]'))


def is_e_level(line):
    """logcat threadtime 中优先级是独立的一列（V/D/I/W/E/F），用字符串判断 E 级。"""
    return 'E' in line.split()


def hex_token(text):
    """从 sha256sum 输出里挑出 64 位十六进制摘要。"""
    for tok in text.split():
        if len(tok) == 64 and all(c in '0123456789abcdef' for c in tok.lower()):
            return tok.lower()
    return None


def wait_boot(proc, limit, baseline):
    """轮询 adb devices + getprop sys.boot_completed，识别本实例 serial 并记录耗时。"""
    global SERIAL
    t0 = time.time()
    online_at = boot_at = None
    boot_completed = ''
    early_exit = None
    while time.time() - t0 < limit:
        if proc.poll() is not None:
            early_exit = proc.returncode
            print(f'=== emulator 提前退出 code={early_exit} ===', flush=True)
            break
        if SERIAL is None:
            # 只认「启动后新出现」的序列号：用户正在运行的实例在 baseline 里，永不被选中。
            diff = sorted(online_serials() - baseline)
            if diff:
                SERIAL = diff[0]
                online_at = int(time.time() - t0)
                print(f'=== 本实例 adb 上线 serial={SERIAL} @ {online_at}s ===', flush=True)
        if SERIAL is not None:
            bc = adb_sh('getprop sys.boot_completed').strip()
            if bc == '1':
                boot_completed = bc
                boot_at = int(time.time() - t0)
                print(f'=== sys.boot_completed=1 @ {boot_at}s ===', flush=True)
                break
        time.sleep(3)
    return {
        'online_s': online_at,
        'boot_completed_s': boot_at,
        'boot_completed': boot_completed,
        'emulator_early_exit': early_exit,
        'waited_s': int(time.time() - t0),
    }


def save_screencap(path):
    """adb exec-out screencap -p 存为二进制 PNG（不走 text 解码）。"""
    try:
        r = subprocess.run(adb_cmd('exec-out', 'screencap', '-p'),
                           capture_output=True, timeout=60)
        data = r.stdout or b''
        with open(path, 'wb') as f:
            f.write(data)
        return {'path': path, 'bytes': len(data), 'png': data.startswith(b'\x89PNG')}
    except subprocess.TimeoutExpired:
        return {'path': path, 'bytes': 0, 'png': False}


def collect_evidence(png_path):
    """开机后采集全部检查项并逐项打印，结果装进 ev 字典。"""
    ev = {}

    # 1) 真实内核身份：/proc/version 是唯一判据；uname -r 仅参考（被 avd_hide 伪装）。
    ev['proc_version'] = adb_sh('cat /proc/version')
    ev['uname_r'] = adb_sh('uname -r')
    print('=== /proc/version（真实内核，唯一判据）===')
    print(ev['proc_version'])
    print('=== uname -r（仅供参考，avd_hide 会伪装，勿据此判断）===')
    print(ev['uname_r'])

    # 2) 桌面 / 图形栈
    ev['bootanim'] = adb_sh('getprop init.svc.bootanim')
    ev['surfaceflinger_pid'] = adb_sh('pidof surfaceflinger')
    ps_out = adb_sh('ps -A')
    ev['ps_desktop_lines'] = [
        l for l in ps_out.splitlines()
        if any(k in l.lower() for k in ('systemui', 'nexus', 'launcher'))
    ]
    print('=== 桌面 / 图形栈 ===')
    print('init.svc.bootanim :', ev['bootanim'])
    print('surfaceflinger pid:', ev['surfaceflinger_pid'])
    print('ps -A 中 SystemUI / nexuslauncher 命中行:')
    for l in ev['ps_desktop_lines']:
        print('   ', l)

    # 3) goldfish 三节点（只读，绝不删除 / 改名 /dev/goldfish_pipe*）
    dev_tokens = set(adb_sh('ls /dev/').split())
    ev['goldfish_nodes'] = {
        n: (n.rsplit('/', 1)[-1] in dev_tokens) for n in GOLDFISH_NODES
    }
    print('=== goldfish 三节点 ===')
    for n, ok in ev['goldfish_nodes'].items():
        print(f'   {n:<40} {"OK" if ok else "MISSING"}')

    # 4) KSU root + ksud
    ev['su_id'] = adb_sh('su -c "id"')
    ev['ksud_version'] = adb_sh(f'su -c "{KSUD_BIN} -V"')
    print('=== KSU / root ===')
    print('su -c id :', ev['su_id'], '（期望 context=u:r:ksu:s0）')
    print('ksud -V  :', ev['ksud_version'])

    # 5) 模块链路
    modules_out = adb_sh(f'su -c "ls {MODULES_DIR}"')
    ev['module_names'] = [] if is_missing(modules_out) else [t for t in modules_out.split() if t]
    ev['module_count'] = len(ev['module_names'])

    tricky_prop = su_read(TRICKY_PROP)
    ev['tricky_store_module_prop'] = tricky_prop
    ev['tricky_store_version'] = None
    if not is_missing(tricky_prop):
        for l in tricky_prop.splitlines():
            if l.strip().startswith('version='):
                ev['tricky_store_version'] = l.strip().split('=', 1)[1]
                break

    ev['tee_simulator_pid'] = adb_sh('su -c "pidof TEESimulator"')

    ks_pid = adb_sh('su -c "pidof keystore2"').split()
    ks_pid = ks_pid[0] if ks_pid else ''
    maps_out = adb_sh(f'su -c "cat /proc/{ks_pid}/maps"', timeout=30) if ks_pid else ''
    ev['keystore2_pid'] = ks_pid
    ev['libTEESimulator_map_count'] = (
        0 if is_missing(maps_out) else sum(1 for l in maps_out.splitlines() if 'libTEESimulator' in l)
    )
    print('=== 模块链路 ===')
    print('模块数量:', ev['module_count'], ev['module_names'])
    print('tricky_store/module.prop version:', ev['tricky_store_version'])
    print('TEESimulator pid:', ev['tee_simulator_pid'])
    print('keystore2 pid:', ks_pid, ' libTEESimulator 注入处数:', ev['libTEESimulator_map_count'])

    # 6) keybox / target / TA Enhanced .health_state
    keybox_raw = adb_sh(f'su -c "sha256sum {KEYBOX_XML}"')
    ev['keybox_sha256'] = hex_token(keybox_raw)
    ev['keybox_sha256_raw'] = keybox_raw

    target_raw = su_read(TARGET_TXT)
    ev['target_txt_lines'] = (
        None if is_missing(target_raw) else len([l for l in target_raw.splitlines() if l.strip()])
    )
    ev['target_txt_raw'] = target_raw

    health_raw = su_read(HEALTH_STATE)
    health = {'raw': health_raw, 'status': None, 'restarts': None}
    if not is_missing(health_raw):
        try:  # 兼容 JSON 与 key=value 两种写法
            obj = json.loads(health_raw)
            health['status'] = obj.get('health') or obj.get('status')
            health['restarts'] = obj.get('restarts')
        except (ValueError, TypeError):
            for l in health_raw.splitlines():
                low = l.lower()
                if 'health' in low or 'status' in low:
                    health['status'] = l.strip()
                if 'restart' in low:
                    health['restarts'] = l.strip()
    ev['health_state'] = health
    print('=== keybox / target / TA Enhanced ===')
    print('keybox.xml sha256:', ev['keybox_sha256'])
    print('target.txt 行数  :', ev['target_txt_lines'])
    print('.health_state status/restarts:', health['status'], '/', health['restarts'])
    if not is_missing(health_raw):
        print(health_raw)

    # 7) logcat: TEESimulator 的 E 级错误条数 + 最近 10 条
    logcat = adb_sh('su -c "logcat -d -b all -t 1500"', timeout=60)
    tee_lines = [l for l in logcat.splitlines() if 'TEESimulator' in l]
    ev['logcat_tee_error_count'] = sum(1 for l in tee_lines if is_e_level(l))
    ev['logcat_tee_recent10'] = tee_lines[-10:]
    print('=== logcat TEESimulator ===')
    print('E 级错误条数:', ev['logcat_tee_error_count'])
    print('最近 10 条 TEESimulator 日志:')
    for l in tee_lines[-10:]:
        print('   ', l)

    # 8) 桌面截图
    ev['screenshot'] = save_screencap(png_path)
    print('=== 截图 ===')
    print(f"{ev['screenshot']['path']} ({ev['screenshot']['bytes']} bytes, "
          f"png={ev['screenshot']['png']})")
    return ev


def make_verdict(ev, boot):
    """按铁律的通过标准给出硬判据；其余项目作为诊断信息一并记录。"""
    nodes_ok = all(ev['goldfish_nodes'].values())
    desktop = (bool(ev['surfaceflinger_pid'])
               and 'stopped' in ev['bootanim']
               and bool(ev['ps_desktop_lines']))
    ksu_root = ('u:r:ksu:s0' in ev['su_id']) and ('uid=0' in ev['su_id'])
    module_chain = (bool(ev['ksud_version']) and not is_missing(ev['ksud_version'])
                    and ev['module_count'] > 0
                    and bool(ev['tee_simulator_pid'])
                    and ev['libTEESimulator_map_count'] >= 1)

    checks = {
        'boot_completed': boot['boot_completed'] == '1',
        'proc_version_present': bool(ev['proc_version']) and not is_missing(ev['proc_version']),
        'desktop': desktop,
        'goldfish_nodes': nodes_ok,
        'ksu_root': ksu_root,
        'module_chain': module_chain,
        # 以下为诊断项，记录但不作为硬判据
        'tricky_store_version_present': bool(ev['tricky_store_version']),
        'keybox_sha_present': ev['keybox_sha256'] is not None,
        'target_txt_present': ev['target_txt_lines'] is not None,
        'logcat_tee_clean': ev['logcat_tee_error_count'] == 0,
        'screenshot_ok': ev['screenshot']['png'],
    }
    gates = ('boot_completed', 'proc_version_present', 'desktop',
             'goldfish_nodes', 'ksu_root', 'module_chain')
    fail = [k for k in gates if not checks[k]]
    verdict = 'PASS' if not fail else 'FAIL'
    return checks, list(gates), fail, verdict


def shutdown(proc, log):
    """只关闭本脚本通过 Popen 启动的那一个 emulator 实例。

    铁律说明: proc 是我们自己创建的子进程句柄，terminate()/kill() 仅作用于该 pid，
    既不遍历进程表、也不向任何其它 emulator / adb 进程发信号；用户正在运行的 AVD
    实例（另一个 pid）完全不受影响。并且所有 adb 命令都带 -s <SERIAL> 指向本实例，
    从头到尾不会向别的实例下发任何指令。
    """
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
    log.close()
    print(f'=== 已关闭本脚本启动的 emulator (pid={proc.pid}) ===', flush=True)


def parse_args():
    p = argparse.ArgumentParser(
        description='无侵入验证新内核：以 -kernel 启动独立 AVD 实例，采集证据并输出 PASS/FAIL。')
    p.add_argument('kernel_path', help='待验证的内核文件路径')
    p.add_argument('--timeout', type=int, default=300,
                   help='开机等待上限秒数（默认 300，亦支持 --timeout=300）')
    p.add_argument('--headed', action='store_true',
                   help='带窗口启动（默认 -no-window 无头）')
    return p.parse_args()


def main():
    global SERIAL
    args = parse_args()  # --help 在此提前退出，绝不会启动模拟器
    if not os.path.isfile(args.kernel_path):
        print(f'内核文件不存在: {args.kernel_path}', file=sys.stderr)
        return 2

    ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    png_path = f'/tmp/emu_verify_{ts}.png'
    json_path = f'/tmp/emu_verify_{ts}.json'
    emu_log_path = f'/tmp/emu_verify_{ts}.emu.log'

    with open(args.kernel_path, 'rb') as f:
        kdata = f.read()
    kernel_sha = hashlib.sha256(kdata).hexdigest()

    emu_args = [EMU, AVD, '-kernel', os.path.abspath(args.kernel_path),
                '-no-snapshot-load', '-no-audio']
    if not args.headed:
        emu_args.append('-no-window')
    print('CMD:', ' '.join(emu_args), flush=True)
    print(f'kernel sha256={kernel_sha} bytes={len(kdata)}', flush=True)

    baseline = online_serials()  # 记录启动前已在线的设备，用于识别「本实例」
    log = open(emu_log_path, 'w')
    proc = subprocess.Popen(emu_args, stdout=log, stderr=subprocess.STDOUT)
    t_start = time.time()
    try:
        boot = wait_boot(proc, args.timeout, baseline)
        if boot['boot_completed'] == '1':
            time.sleep(8)  # 等桌面与模块链路稳定
            ev = collect_evidence(png_path)
            checks, gates, fail, verdict = make_verdict(ev, boot)
        else:
            ev = {'note': '未开机，跳过证据采集', 'screenshot': save_screencap(png_path)}
            checks, gates, fail, verdict = {}, [], ['boot_completed'], 'FAIL'

        results = {
            'verdict': verdict,
            'timestamp': ts,
            'kernel_path': os.path.abspath(args.kernel_path),
            'kernel_sha256': kernel_sha,
            'kernel_bytes': len(kdata),
            'avd': AVD,
            'emulator': EMU,
            'headed': bool(args.headed),
            'timeout': args.timeout,
            'serial': SERIAL,
            'boot': boot,
            'checks': checks,
            'gates': gates,
            'fail_reasons': fail,
            'evidence': ev,
            'artifacts': {'json': json_path, 'png': png_path, 'emulator_log': emu_log_path},
            'total_s': int(time.time() - t_start),
        }
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f'=== 结果 JSON: {json_path} ===', flush=True)
        print(f'=== VERDICT: {verdict} (fail_reasons={fail}) ===', flush=True)
        print(f'=== 总耗时: {results["total_s"]}s ===', flush=True)
        rc = 0 if verdict == 'PASS' else 1
    except Exception as e:
        # 兜底：采集异常也落一份 FAIL 的 JSON，随后在 finally 中关闭本实例
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump({'verdict': 'FAIL', 'error': repr(e), 'timestamp': ts},
                      f, ensure_ascii=False, indent=2)
        print(f'=== 采集异常: {e!r} ===', flush=True)
        rc = 1
    finally:
        shutdown(proc, log)
    return rc


if __name__ == '__main__':
    sys.exit(main())
