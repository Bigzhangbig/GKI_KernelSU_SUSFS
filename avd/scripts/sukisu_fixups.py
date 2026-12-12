#!/usr/bin/env python3
"""SukiSU-Ultra builtin 的 SUSFS Priority UID Filter 守卫修复（幂等）。
与 scripts/kernelsu.sh 中的同名逻辑一致；独立出来供重放脚本调用。"""
import os
import re
import sys

ksu_dir = sys.argv[1]

kconfig_path = os.path.join(ksu_dir, 'kernel', 'Kconfig')
if os.path.exists(kconfig_path):
    c = open(kconfig_path).read()
    if 'KSU_SUSFS_PRIORITY_UID_FILTER' not in c:
        c = c.replace(
            'endmenu\n\nendmenu',
            'config KSU_SUSFS_PRIORITY_UID_FILTER\n'
            '\tbool "Enable priority uid filter for susfs"\n'
            '\tdepends on KSU_SUSFS\n\tdefault y\n\nendmenu\n\nendmenu')
        open(kconfig_path, 'w').write(c)

pkg_path = os.path.join(ksu_dir, 'kernel', 'manager', 'pkg_observer.c')
if os.path.exists(pkg_path):
    c = open(pkg_path).read()
    c = re.sub(
        r'(\n[ \t]*)susfs_parse_priority_app_strings\(\);',
        r'\1#if defined(CONFIG_KSU_SUSFS) && defined(CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER)'
        r'\1susfs_parse_priority_app_strings();\1#endif',
        c)
    open(pkg_path, 'w').write(c)

disp_path = os.path.join(ksu_dir, 'kernel', 'supercall', 'dispatch.c')
if os.path.exists(disp_path):
    c = open(disp_path).read()
    c = re.sub(
        r'(\n[ \t]*)case CMD_SUSFS_SET_PRIORITY_UID_FILTER:\s*\n'
        r'[ \t]*susfs_set_priority_uid_filter\(arg\);\s*\n[ \t]*return 0;',
        r'\1#ifdef CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER'
        r'\1case CMD_SUSFS_SET_PRIORITY_UID_FILTER:'
        r'\1    susfs_set_priority_uid_filter(arg);\1    return 0;\1#endif',
        c)
    open(disp_path, 'w').write(c)

print('fixups applied (idempotent)')