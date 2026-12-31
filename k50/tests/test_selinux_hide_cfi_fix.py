"""Regression guard for the SELinux hide CFI symbol and fake-status fixes.

The K50 5.10 kernel mangles Android CFI hook symbols as
handle_selinux_setprocattr$<hash>.cfi_jt. KernelSU's variant resolver only
accepted '.' suffixes, so selinux_hide failed to attach its LSM hooks and was
rolled back.  The same patch makes sure the status page exists before the fake
status snapshot is taken on this device's boot order.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parents[1] / "patches" / "selinux-hide-cfi-fix.patch"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "c8051be3"
BUILDER = Path(__file__).resolve().parents[1] / "scripts" / "kernel_builder.py"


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
    added = []
    for line in section.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("+"):
            added.append(line[1:])
    return added


class SelinuxHideCfiFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PATCH.read_text(encoding="utf-8-sig")
        cls.sections = split_sections(cls.text)

    def test_patch_targets_both_fix_points(self):
        self.assertIn("kernel/infra/symbol_resolver.c", self.sections)
        self.assertIn("kernel/feature/selinux_hide.c", self.sections)
        resolver_added = "".join(changed_lines(self.sections["kernel/infra/symbol_resolver.c"]))
        self.assertIn("name[ctx->symbol_len] != '$'", resolver_added)
        hide_added = "".join(changed_lines(self.sections["kernel/feature/selinux_hide.c"]))
        self.assertIn("if (!selinux_state.status_page)", hide_added)
        self.assertIn("selinux_kernel_status_page(&selinux_state);", hide_added)

    def test_patched_resolver_accepts_cfi_hash_suffix(self):
        with tempfile.TemporaryDirectory(prefix="selinux-hide-cfi-") as tmp:
            root = Path(tmp)
            (root / "kernel" / "infra").mkdir(parents=True)
            shutil.copyfile(FIXTURES / "kernel" / "infra" / "symbol_resolver.c",
                            root / "kernel" / "infra" / "symbol_resolver.c")
            sub_patch = root / "subset.patch"
            sub_patch.write_text(self.sections["kernel/infra/symbol_resolver.c"])
            for args in (["git", "apply", "--check", str(sub_patch)], ["git", "apply", str(sub_patch)]):
                subprocess.run(args, cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            patched = (root / "kernel" / "infra" / "symbol_resolver.c").read_text()
            clean = (FIXTURES / "kernel" / "infra" / "symbol_resolver.c").read_text()
            self.assertNotEqual(patched, clean)
            match = re.search(
                r"if \(strcmp\(name, ctx->symbol_name\) != 0\) \{\s*"
                r"if \(([^;]*?)\)\s*return 0;\s*\}",
                patched, re.S)
            self.assertIsNotNone(match)
            condition = " ".join(match.group(1).split())
            harness = root / "harness.c"
            harness.write_text(r'''
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
struct lookup_ctx { const char *symbol_name; size_t symbol_len; };
static int accept_name(const char *name, const struct lookup_ctx *ctx) {
    size_t name_len = strlen(name);
    if (strcmp(name, ctx->symbol_name) != 0) {
        if (''' + condition + r''')
            return 0;
    }
    return 1;
}
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "CHECK failed line %d: %s\n", __LINE__, #x); return 1; } } while (0)
int main(void) {
    const char *sym = "handle_selinux_setprocattr";
    struct lookup_ctx ctx = { sym, strlen(sym) };
    CHECK(accept_name("handle_selinux_setprocattr$45db7d02d648e3b571a2f70e09279a80", &ctx));
    CHECK(accept_name("handle_selinux_setprocattr$45db7d02d648e3b571a2f70e09279a80.cfi_jt", &ctx));
    CHECK(accept_name("handle_selinux_setprocattr.cfi_jt", &ctx));
    CHECK(accept_name("handle_selinux_setprocattr.llvm.123", &ctx));
    CHECK(accept_name("handle_selinux_setprocattr", &ctx));
    CHECK(!accept_name("handle_selinux_setprocattr_extra", &ctx));
    CHECK(!accept_name("handle_selinux_setprocattrX", &ctx));
    CHECK(!accept_name("handle_selinux_inode_setxattr", &ctx));
    return 0;
}
''')
            binary = root / "harness"
            compiled = subprocess.run(
                [os.environ.get("CC", "cc"), "-std=c11", "-Werror", str(harness), "-o", str(binary)],
                capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            ran = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)

    def test_builder_applies_fix_patch_after_susfs_patch(self):
        source = BUILDER.read_text()
        self.assertIn('SELINUX_HIDE_FIX_PATCH = Path(__file__).resolve().parents[1] / "patches/selinux-hide-cfi-fix.patch"', source)
        self.assertIn("def apply_selinux_hide_fix_patch(self):", source)
        self.assertIn("self.apply_selinux_hide_fix_patch()", source)
        self.assertLess(source.index("self._run_cmd(f\"git apply {susfs_ksu_patch}\")"),
                        source.index("self.apply_selinux_hide_fix_patch()"))


if __name__ == "__main__":
    unittest.main()
