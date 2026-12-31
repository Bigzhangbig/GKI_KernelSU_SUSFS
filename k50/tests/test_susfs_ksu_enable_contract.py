"""Regression guard for the SUSFS KernelSU integration patch on c8051be3.

The working phone baseline needs the legacy manual-hook entry points exported
by KernelSU (common fs/exec.c, fs/open.c, fs/stat.c, fs/read_write.c,
drivers/input/input.c and kernel/sys.c call them), while the c8051be3 new
upstream features must stay intact.  These tests apply the recipe patch to the
checked-in c8051be3 Kbuild/init.c fixtures (no VM needed) and inspect the diff.
"""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parents[1] / "patches" / "susfs-ksu-enable.patch"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "c8051be3"

HOOK_OBJECTS = (
    "hook/lsm_hook.o",
    "hook/syscall_event_bridge.o",
    "hook/syscall_hook_manager.o",
    "hook/tp_marker.o",
    "hook/arm64/patch_memory.o",
    "hook/arm64/syscall_hook.o",
)

UPSTREAM_INIT_CALLS = (
    "ksu_syscall_hook_init();",
    "ksu_feature_init();",
    "ksu_sulog_init();",
    "ksu_adb_root_init();",
    "ksu_lsm_hook_init();",
    "ksu_selinux_hide_init();",
    "ksu_avc_spoof_init();",
    "ksu_shell_su_adb_only_init();",
    "ksu_supercalls_init();",
    "ksu_app_profile_init();",
    "ksu_extension_init();",
    "ksu_extension_register_all();",
    "ksu_allowlist_init();",
    "ksu_throne_tracker_init();",
    "ksu_ksud_init();",
    "ksu_preinit_init();",
    "ksu_file_wrapper_init();",
    "susfs_init();",
    "ksu_setuid_hook_init();",
    "ksu_sucompat_init();",
)

LEGACY_EXPORTS = (
    "DEFINE_STATIC_KEY_TRUE(ksu_su_compat_enabled);",
    "int ksu_handle_execveat(",
    "int ksu_handle_execveat_sucompat(",
    "int ksu_handle_post_execveat_sucompat(",
    "int ksu_handle_faccessat(",
    "int ksu_handle_stat(",
    "int ksu_handle_execveat_init(",
    "int ksu_handle_execveat_ksud(",
    "int ksu_handle_setresuid(",
    "int ksu_handle_setresuid_after_syscall(",
    "void ksu_handle_sys_read(unsigned int fd)",
    "void ksu_handle_vfs_fstat(",
    "int ksu_handle_sys_reboot(",
    "ksu_setup_preinit_file(",
    "ksu_preinit_handle_post_execveat(",
    "ksu_sulog_capture_sucompat_kernel(",
    "ksu_adb_root_handle_execveat_filename(",
    "ksu_handle_execveat_sucompat_regs(",
)

PROTECTED_UPSTREAM_FUNCTIONS = (
    "ksu_selinux_hide_enable(",
    "my_write_context(",
    "my_write_access(",
    "my_setprocattr(",
    "my_inode_setxattr(",
    "ksu_selinux_hide_handle_second_stage(",
    "ksu_selinux_hide_handle_post_fs_data(",
    "ksu_selinux_hide_drop_backup_if_unused(",
    "do_report_event(",
    "do_manage_mark(",
)


def split_sections(text):
    sections = {}
    current = None
    buffer = []
    for line in text.splitlines(True):
        if line.startswith("diff --git "):
            if current is not None:
                sections[current] = "".join(buffer)
            match = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            if not match:
                raise AssertionError("malformed diff header: " + line)
            current = match.group(2)
            buffer = [line]
        elif current is not None:
            buffer.append(line)
    if current is not None:
        sections[current] = "".join(buffer)
    return sections


def changed_lines(section):
    added, removed = [], []
    for line in section.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added.append(line[1:])
        elif line.startswith("-"):
            removed.append(line[1:])
    return added, removed


class SusfsKsuPatchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PATCH.read_text(encoding="utf-8-sig")
        cls.sections = split_sections(cls.text)
        cls.added = []
        cls.removed = []
        for section in cls.sections.values():
            added, removed = changed_lines(section)
            cls.added.extend(added)
            cls.removed.extend(removed)

    def test_kbuild_and_init_keep_new_upstream_symbols_after_apply(self):
        self.assertIn("kernel/Kbuild", self.sections)
        self.assertIn("kernel/core/init.c", self.sections)
        with tempfile.TemporaryDirectory(prefix="susfs-ksu-contract-") as tmp:
            root = Path(tmp)
            (root / "kernel" / "core").mkdir(parents=True)
            shutil.copyfile(FIXTURES / "kernel" / "Kbuild", root / "kernel" / "Kbuild")
            shutil.copyfile(FIXTURES / "kernel" / "core" / "init.c", root / "kernel" / "core" / "init.c")
            sub_patch = root / "subset.patch"
            sub_patch.write_text(self.sections["kernel/Kbuild"] + self.sections["kernel/core/init.c"])
            subprocess.run(["git", "apply", "--check", str(sub_patch)], cwd=root,
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            subprocess.run(["git", "apply", str(sub_patch)], cwd=root,
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            kbuild = (root / "kernel" / "Kbuild").read_text()
            init_c = (root / "kernel" / "core" / "init.c").read_text()
        for target in HOOK_OBJECTS:
            self.assertIn("kernelsu-objs += " + target, kbuild)
        self.assertIn("## For susfs stuff ##", kbuild)
        self.assertIn("SUSFS_VERSION", kbuild)
        for call in UPSTREAM_INIT_CALLS:
            self.assertIn(call, init_c)
        # The native syscall hook manager stays compiled and its init call remains
        # under the non-SUSFS branch; manual-hook mode uses setuid/sucompat init.
        self.assertIn("ksu_syscall_hook_manager_init();", init_c)
        self.assertIn("ksu_syscall_hook_manager_exit();", init_c)
        self.assertIn("susfs_start_sdcard_monitor_fn();", "".join(self.added))
        self.assertIn("ksu_handle_sys_reboot(int magic1", "".join(self.added))

    def test_legacy_manual_hook_entry_points_are_exported(self):
        added = "".join(self.added)
        for symbol in LEGACY_EXPORTS:
            with self.subTest(symbol=symbol):
                self.assertIn(symbol, added)
        for symbol in ("susfs_parse_priority_app_strings", "susfs_parse_sus_path_app_strings",
                       "susfs_set_batch_sid", "susfs_add_sus_type", "susfs_add_sus_avd_allowed_by_type"):
            self.assertIn(symbol, added)

    def test_patch_does_not_delete_large_upstream_implementations(self):
        # c8051be3 upstream files must only be adapted, not reverted wholesale.
        self.assertLessEqual(len(self.removed), 100)
        for path, section in self.sections.items():
            _, removed = changed_lines(section)
            self.assertLessEqual(len(removed), 25, f"patch deletes too much from {path}")
        for path in ("kernel/feature/selinux_hide.c", "kernel/supercall/dispatch.c",
                     "kernel/sulog/event.c", "kernel/runtime/ksud_integration.c"):
            _, removed = changed_lines(self.sections[path])
            self.assertLessEqual(len(removed), 20, f"possible upstream revert in {path}")
        removed = "".join(self.removed)
        for symbol in PROTECTED_UPSTREAM_FUNCTIONS:
            with self.subTest(symbol=symbol):
                self.assertNotIn(symbol, removed)
        # The new selinux_hide implementation must stay present in the added/kept source.
        self.assertIn("my_inode_setxattr", PATCH.read_text(encoding="utf-8-sig"))
        self.assertIn("handle_selinux_inode_setxattr", "".join(self.added))
        self.assertIn("handle_selinux_setprocattr", "".join(self.added))


if __name__ == "__main__":
    unittest.main()
