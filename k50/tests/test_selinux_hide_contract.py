"""Check the real SELinux hide routing boundary implemented in the common tree.

The C harness exercises actual common wrappers with their callees replaced by
argument-recording stubs. It proves routing and return propagation, not the
correctness of SELinux policy decisions inside those callees.

Under SUSFS 2.4.0 the SELinux-hide implementation lives in the common tree
(susfs_selinux_setprocattr / susfs_sel_write_context / susfs_sel_write_access),
while KernelSU only provides the fake status page and the running/enabled
flags exported to common.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


WRAPPERS = ("handle_selinux_setprocattr", "handle_sel_write_context", "handle_sel_write_access")


def function(source, name):
    match = re.search(r"\b(?:static\s+)?(?:int|ssize_t)\s+" + re.escape(name)
                      + r"\s*\([^;]*?\)\s*\{", source, re.S)
    if not match:
        raise AssertionError("missing actual SELinux helper: " + name)
    depth = 0
    for index in range(match.end() - 1, len(source)):
        depth += (source[index] == "{") - (source[index] == "}")
        if depth == 0:
            return source[match.start():index + 1]
    raise AssertionError("unterminated actual SELinux helper: " + name)


def reject_fake_state(text, label):
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    if re.search(r"\bfake_state\b", code):
        raise AssertionError("obsolete or fabricated fake_state in " + str(label))


def check_declarations(builtin, hooks, filesystem):
    for pattern in (
        r"bool\s+ksu_selinux_hide_enabled\s+__read_mostly\s*=",
        r"bool\s+ksu_selinux_hide_running\s+__read_mostly\s*=",
        r"DEFINE_STATIC_KEY_FALSE\(fake_status_initialize_key\);",
        r"struct\s+page\s+\*fake_status\s*=",
        r"(?m)^void\s+initialize_fake_status\(\)",
        r"(?m)^void\s+ksu_selinux_hide_handle_second_stage\(\)",
        r"(?m)^void\s+ksu_selinux_hide_handle_post_fs_data\(\)",
        r"(?m)^void\s+ksu_selinux_hide_drop_backup_if_unused\(\)",
    ):
        if not re.search(pattern, builtin):
            raise AssertionError("builtin selinux_hide missing SUSFS export: " + pattern)
    for pattern in (
        r"extern\s+bool\s+ksu_selinux_hide_running\s+__read_mostly;",
        r"handle_selinux_setprocattr\s*\(const char \*name, void \*value, size_t size\)[^{]*\{"
        r"[^}]*susfs_selinux_setprocattr\s*\(name, value, size\)",
    ):
        if not re.search(pattern, hooks, re.S):
            raise AssertionError("common hooks.c missing SUSFS routing: " + pattern)
    for pattern in (
        r"extern\s+bool\s+ksu_selinux_hide_running\s+__read_mostly;",
        r"extern\s+struct\s+page\s+\*fake_status;",
        r"extern\s+struct\s+static_key_false\s+fake_status_initialize_key;",
        r"extern\s+void\s+initialize_fake_status\(void\);",
    ):
        if not re.search(pattern, filesystem):
            raise AssertionError("common selinuxfs.c missing fake-status ABI: " + pattern)
    for name in ("context", "access"):
        if not re.search(
                r"handle_sel_write_" + name + r"\s*\(struct file \*file, char \*buf, size_t size\)[^{]*\{[^}]*"
                r"susfs_sel_write_" + name + r"\s*\(file, buf, size\)", filesystem, re.S):
            raise AssertionError("common selinuxfs.c missing SUSFS routing: " + name)
    if not re.search(r"#ifdef CONFIG_KSU_SUSFS\s*LSM_HOOK_INIT\(setprocattr, handle_selinux_setprocattr\),\s*"
                     r"#else\s*LSM_HOOK_INIT\(setprocattr, selinux_setprocattr\)", hooks):
        raise AssertionError("LSM setprocattr must register the gated wrapper and original fallback")
    for operation in ("ACCESS", "CONTEXT"):
        suffix = operation.lower()
        if not re.search(r"#ifdef CONFIG_KSU_SUSFS\s*\[SEL_" + operation + r"\]\s*=\s*handle_sel_write_" + suffix
                         + r",\s*#else\s*\[SEL_" + operation + r"\]\s*=\s*sel_write_" + suffix, filesystem):
            raise AssertionError("SEL_" + operation + " must register the gated wrapper and original fallback")
    if not re.search(r"#ifdef CONFIG_KSU_SUSFS\s*\[SEL_ACCESS\]\s*=\s*handle_sel_write_access,", filesystem):
        raise AssertionError("SEL_ACCESS table entry missing")
    for legacy in ("my_setprocattr", "my_write_context", "my_write_access"):
        if re.search(r"\b" + legacy + r"\b", hooks + filesystem):
            raise AssertionError("common must not delegate to obsolete builtin export: " + legacy)


def harness(wrappers):
    return r'''
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#define likely(x) (x)
struct file { int unused; };
struct kuid { unsigned val; };
static struct kuid uid;
static struct kuid current_uid(void) { return uid; }
static bool ksu_selinux_hide_running, bad_arguments;
static int delegated[3], fallback[3];
static int set_result;
static ssize_t write_result;
static const char *expected_name;
static void *expected_value;
static struct file *expected_file;
static size_t expected_size;
static int selinux_setprocattr(const char *name, void *value, size_t size) {
    ++fallback[0];
    if (name != expected_name || value != expected_value || size != expected_size) bad_arguments = true;
    return set_result;
}
static int susfs_selinux_setprocattr(const char *name, void *value, size_t size) {
    ++delegated[0];
    if (name != expected_name || value != expected_value || size != expected_size) bad_arguments = true;
    return set_result;
}
static ssize_t record_write(int index, bool delegate, struct file *file, char *buf, size_t size) {
    if (delegate) ++delegated[index]; else ++fallback[index];
    if (file != expected_file || buf != expected_value || size != expected_size) bad_arguments = true;
    return write_result;
}
static ssize_t sel_write_context(struct file *file, char *buf, size_t size) { return record_write(1, false, file, buf, size); }
static ssize_t susfs_sel_write_context(struct file *file, char *buf, size_t size) { return record_write(1, true, file, buf, size); }
static ssize_t sel_write_access(struct file *file, char *buf, size_t size) { return record_write(2, false, file, buf, size); }
static ssize_t susfs_sel_write_access(struct file *file, char *buf, size_t size) { return record_write(2, true, file, buf, size); }
''' + wrappers + r'''
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "SELinux routing CHECK line %d: %s\n", __LINE__, #x); return 1; } } while (0)
int main(void) {
    struct file file = {7};
    char value[] = "u:r:untrusted_app:s0\n";
    const char original[] = "u:r:untrusted_app:s0\n";
    const char *names[] = {"current", "exec", "prev", "fscreate", "current.extra"};
    unsigned uids[] = {0, 9999, 10000, 101000};
    size_t sizes[] = {0, sizeof(value)};
    int results[] = {-13, 0, 37};
    for (size_t u = 0; u < sizeof(uids) / sizeof(uids[0]); ++u)
    for (int running = 0; running <= 1; ++running)
    for (size_t n = 0; n < sizeof(names) / sizeof(names[0]); ++n)
    for (size_t z = 0; z < sizeof(sizes) / sizeof(sizes[0]); ++z)
    for (size_t r = 0; r < sizeof(results) / sizeof(results[0]); ++r) {
        memset(delegated, 0, sizeof(delegated)); memset(fallback, 0, sizeof(fallback));
        bad_arguments = false;
        uid.val = uids[u]; ksu_selinux_hide_running = running;
        expected_name = names[n]; expected_value = value; expected_file = &file; expected_size = sizes[z];
        set_result = results[r]; write_result = results[r];
        bool write_delegate = uids[u] >= 10000 && running;
        bool set_delegate = write_delegate && !strcmp(names[n], "current");
        CHECK(handle_selinux_setprocattr(names[n], value, sizes[z]) == results[r]);
        CHECK(handle_sel_write_context(&file, value, sizes[z]) == (ssize_t)results[r]);
        CHECK(handle_sel_write_access(&file, value, sizes[z]) == (ssize_t)results[r]);
        CHECK(delegated[0] == set_delegate && fallback[0] == !set_delegate);
        CHECK(delegated[1] == write_delegate && fallback[1] == !write_delegate);
        CHECK(delegated[2] == write_delegate && fallback[2] == !write_delegate);
        CHECK(!bad_arguments && memcmp(value, original, sizeof(value)) == 0);
    }
    puts("actual SELinux wrappers: UID/running/current gates, original fallbacks, susfs arguments/returns pass");
    return 0;
}
'''


def run_harness(wrappers, directory, label, success=True):
    c_file, binary = directory / (label + ".c"), directory / label
    c_file.write_text(harness(wrappers))
    compiled = subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Werror", "-Wno-unused-function",
                               str(c_file), "-o", str(binary)], capture_output=True, text=True)
    if compiled.returncode:
        raise AssertionError(label + " did not compile:\n" + compiled.stderr)
    result = subprocess.run([str(binary)], capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise AssertionError(label + " unexpected result:\n" + result.stdout + result.stderr)
    print(result.stdout.strip() if success else label + ": failure detected")


def check_sources(source, common):
    for root in (source / "kernel", common / "security/selinux"):
        for path in root.rglob("*"):
            if path.suffix in (".c", ".h") and path.is_file():
                reject_fake_state(path.read_text(encoding="utf-8-sig"), path)
    if (source / "kernel/feature/selinux_hide_susfs.c").exists():
        raise AssertionError("obsolete builtin selinux_hide_susfs.c must not be present")
    builtin = (source / "kernel/feature/selinux_hide.c").read_text()
    hooks = (common / "security/selinux/hooks.c").read_text()
    filesystem = (common / "security/selinux/selinuxfs.c").read_text()
    check_declarations(builtin, hooks, filesystem)
    wrappers = "\n".join((function(hooks, WRAPPERS[0]), *(function(filesystem, name) for name in WRAPPERS[1:])))
    with tempfile.TemporaryDirectory(prefix="sukisu-selinux-routing-") as tmp:
        directory = Path(tmp)
        run_harness(wrappers, directory, "actual_selinux_routing")
        for label, old, new in (
            ("wrong_running_gate", "ksu_selinux_hide_running", "false"),
            ("wrong_uid_boundary", ">= 10000", ">= 9999"),
            ("wrong_current_gate", '!strcmp(name, "current")', "false"),
            ("wrong_delegate_size", "susfs_sel_write_access(file, buf, size)", "susfs_sel_write_access(file, buf, size + 1)"),
            ("wrong_delegate_return", "return susfs_selinux_setprocattr(name, value, size);", "(void)susfs_selinux_setprocattr(name, value, size); return 0;"),
        ):
            if old not in wrappers:
                raise AssertionError("missing exact mutation target: " + label)
            run_harness(wrappers.replace(old, new, 1), directory, label, False)
    try:
        reject_fake_state("extern struct selinux_state fake_state;", "old ABI negative sample")
    except AssertionError:
        print("obsolete fake_state declaration: failure detected")
    else:
        raise AssertionError("old SELinux ABI must be rejected")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--common", type=Path, required=True)
    args = parser.parse_args()
    check_sources(args.source, args.common)


if __name__ == "__main__":
    main()
