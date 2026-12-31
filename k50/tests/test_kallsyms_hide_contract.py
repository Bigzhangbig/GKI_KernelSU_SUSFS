"""Compile and exercise the actual kallsyms hide logic added to scripts/kallsyms.c.

The patch is applied to a minimal stand-in for the upstream susfs4ksu
b171b24 kallsyms.c (same is_ignored_symbol shape and the relevant
ksu_susfs_prefixes entries). The resulting C file is compiled and run on the
host, so the assertions execute the real stripping/matching code.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parents[1] / "patches" / "susfs-kallsyms-hide-fix.patch"

# Upstream susfs4ksu b171b24 ksu_susfs_prefixes entries relevant to this test,
# taken from kernel_patches/50_add_susfs_in_gki-android12-5.10.patch.
UPSTREAM_PREFIXES = (
    "do_get_info",
    "do_get_info_legacy",
    "do_lookup_symbols",
    "anon_ksu_ioctl",
    "anon_ksu_release",
    "ksu_ioctl_handlers",
)

HASH = "$2f657f07099d999fae5a724eac12a006"

HIDDEN_SYMBOLS = (
    "do_get_info" + HASH + ".cfi_jt",
    "do_get_info_legacy" + HASH + ".cfi_jt",
    "do_lookup_symbols" + HASH + ".cfi_jt",
    "anon_ksu_ioctl" + HASH + ".cfi_jt",
    "anon_ksu_release" + HASH + ".cfi_jt",
    "avc_ksu_file_sid",
    "ksuver_override",
    "ksuflags_override",
    # Module init symbols: __initcall__/__initstub__ kmod_kernelsu stubs and their .cfi_jt copies.
    "kernelsu_init",
    "__initcall__kmod_kernelsu__272_206_kernelsu_init6",
    "__initcall__kmod_kernelsu__272_206_kernelsu_init6.cfi_jt",
    "__initstub__kmod_kernelsu__272_206_kernelsu_init6",
    "__initstub__kmod_kernelsu__272_206_kernelsu_init6.cfi_jt",
    "do_ksu_adb_root_handle_execve",
    "do_ksu_adb_root_handle_execve.cfi_jt",
    # Existing behaviour that must keep working alongside .cfi_jt stripping.
    "do_get_info" + HASH,
    "do_get_info.llvm.123456.cfi_jt",
)

VISIBLE_SYMBOLS = (
    "skb_checksum.cfi_jt",
    "ip_mc_validate_checksum" + HASH + ".cfi_jt",
    "do_get_info_extra",
    "do_get_info_extra" + HASH + ".cfi_jt",
    "do_get_info_legacy_extra",
    "do_lookup_symbols_extra",
    "anon_ksu_ioctl_native",
    "avc_ksu_file_sid_extra",
    "ksuver_override_extra",
    "ksuflags_override_extra",
    "asus_foo" + HASH + ".cfi_jt",
    "native_symbol.llvm.42.cfi_jt",
    "ip_mc_validate_checksum",
    # Native lookalikes for the module-init prefixes must stay visible.
    "__initstub__kmod_native__1_1_native_init6",
    "__initcall__kmod_native__1_1_native_init6",
    "skb_kernelsu_checksum",
    "skb_do_ksu_checksum",
    "undo_ksu_work",
)


def pre_patch_source():
    prefixes = "\n".join('	"%s",' % name for name in UPSTREAM_PREFIXES)
    return """#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#define KSYM_NAME_LEN 128
static int ksu_susfs_symbol_hide = 1;

static const char * const ignored_symbols[] = {
	"__crc_native",
	NULL
};

static bool is_ignored_symbol(const char *name, char type)
{
	static const char * const ksu_susfs_prefixes[] = {
%s
		NULL
	};
	(void)type;

	const char * const *p;

	if (ksu_susfs_symbol_hide)
		for (p = ksu_susfs_prefixes; *p; p++)
			if (!strcmp(name, *p))
				return true;

	for (p = ignored_symbols; *p; p++)
		if (!strcmp(name, *p))
			return true;
	return false;
}
""" % prefixes


def harness_main():
    hidden = "\n".join('\t\t"%s",' % name for name in HIDDEN_SYMBOLS)
    visible = "\n".join('\t\t"%s",' % name for name in VISIBLE_SYMBOLS)
    return """
int main(void)
{
	const char *hidden[] = {
%s
	};
	const char *visible[] = {
%s
	};
	size_t i;

	for (i = 0; i < sizeof(hidden) / sizeof(hidden[0]); i++) {
		if (!is_ignored_symbol(hidden[i], 't')) {
			printf("FAIL: expected hidden: %%s\\n", hidden[i]);
			return 1;
		}
	}
	for (i = 0; i < sizeof(visible) / sizeof(visible[0]); i++) {
		if (is_ignored_symbol(visible[i], 't')) {
			printf("FAIL: expected visible: %%s\\n", visible[i]);
			return 1;
		}
	}
	printf("PASS: %%zu ksu/susfs symbols hidden, %%zu native symbols kept\\n",
	       sizeof(hidden) / sizeof(hidden[0]),
	       sizeof(visible) / sizeof(visible[0]));
	return 0;
}
""" % (hidden, visible)


class KallsymsHidePatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "kallsyms.c").write_text(pre_patch_source())
        self.patch = self.root / "susfs-kallsyms-hide-fix.patch"
        self.patch.write_bytes(PATCH.read_bytes())

    def test_patch_targets_only_kallsyms_c_and_keeps_strict_prefix_contract(self):
        text = PATCH.read_text()
        self.assertTrue(text.startswith(
            "diff --git a/scripts/kallsyms.c b/scripts/kallsyms.c\n"))
        self.assertIn("ksu_susfs_strict_prefixes", text)
        self.assertIn('".cfi_jt"', text)
        for name in ("avc_ksu_file_sid", "ksuver_override", "ksuflags_override",
                     "kernelsu_", "__initcall__kmod_kernelsu", "__initstub__kmod_kernelsu",
                     "do_ksu_"):
            self.assertIn('"%s"' % name, text)

    def test_applied_patch_hides_stub_and_global_symbols_without_hiding_native_symbols(self):
        subprocess.run(["git", "apply", "--check", str(self.patch)],
                       cwd=self.root, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["git", "apply", str(self.patch)],
                       cwd=self.root, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        patched = (self.root / "scripts" / "kallsyms.c").read_text()
        self.assertNotIn('".cfi_jt"', pre_patch_source())
        self.assertIn('".cfi_jt"', patched)
        compiler = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang")
        if not compiler:
            self.skipTest("no host C compiler available")
        source = self.root / "kallsyms_harness.c"
        binary = self.root / "kallsyms_harness"
        source.write_text(patched + harness_main())
        subprocess.run([compiler, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-o", str(binary), str(source)],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        result = subprocess.run([str(binary)], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertIn("PASS: %d ksu/susfs symbols hidden, %d native symbols kept"
                      % (len(HIDDEN_SYMBOLS), len(VISIBLE_SYMBOLS)), result.stdout)


if __name__ == "__main__":
    unittest.main()
