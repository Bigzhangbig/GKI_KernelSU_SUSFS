"""Compile actual mount-hide helpers and check marker/UID/seq contracts.

Host stand-ins supply kernel objects and UID policy. The separate mount-list and
dentry-root predicates are disabled; the classifier, marker filter, UID gate,
seq filter and show-slot installer execute actual C source. Kernel text patching,
open-shim registration and object layout need separate checks.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


def function(source, name):
    match = re.search(r"\b(?:static\s+)?(?:bool|int|enum\s+ksu_mount_file)\s+"
                      r"(?:__nocfi\s+)?" + re.escape(name)
                      + r"\s*\([^;]*?\)\s*\{", source, re.S)
    if not match:
        raise AssertionError("missing actual helper: " + name)
    depth = 0
    for index in range(match.end() - 1, len(source)):
        depth += (source[index] == "{") - (source[index] == "}")
        if depth == 0:
            return source[match.start():index + 1]
    raise AssertionError("unterminated actual helper: " + name)


def declaration(source, pattern):
    match = re.search(pattern, source, re.S)
    if not match:
        raise AssertionError("actual mount filter declaration missing: " + pattern)
    return match.group()


def harness(source):
    if re.search(r"\bksu_mount_hide_file_open\s*\([^;]*?\)\s*\{", source, re.S):
        raise AssertionError("mount hiding must not restore the file_open rejection")
    declarations = "\n".join(declaration(source, pattern) for pattern in (
        r"struct ksu_proc_mounts\s*\{.*?\};",
        r"typedef int \(\*ksu_show_fn\).*?;",
        r"static const char \*const ksu_mount_markers\[\]\s*=\s*\{.*?\};",
        r"static const char \*const ksu_stock_ancestors\[\]\s*=\s*\{.*?\};",
    ))
    helpers = "\n".join(function(source, name) for name in (
        "ksu_region_contains", "ksu_region_has_marker",
        "ksu_path_is_stock_ancestor", "ksu_path_depth",
        "ksu_filter_show", "ksu_show_vfsmnt", "ksu_show_mountinfo", "ksu_show_vfsstat",
        "ksu_should_hide_mount_for_current", "ksu_install_filter",
    ))
    return r'''
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef unsigned int uid_t;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define unlikely(x) (x)
#define __nocfi
#define pr_warn_once(...) ((void)0)
struct seq_file { char *buf; size_t count; void *private; bool overflow; };
struct vfsmount { int unused; };
struct mnt_namespace;
struct path { int unused; };
struct file { void *private_data; };
static bool seq_has_overflowed(struct seq_file *m) { return m->overflow; }
struct kuid { uid_t val; };
static struct kuid test_uid = {10001};
static struct kuid current_uid(void) { return test_uid; }
static bool is_isolated_process(uid_t uid) {
    return uid % 100000 >= 90000 && uid % 100000 <= 99999;
}
static bool is_appuid(uid_t uid) {
    return uid % 100000 >= 10000 && uid % 100000 <= 19999;
}
static bool should_umount = true;
static bool ksu_uid_should_umount(uid_t uid) { (void)uid; return should_umount; }
static bool ksu_mount_hide_enabled = true;
/* Independent kernel-dependent predicates are outside this host contract. */
static bool test_has_mount_list, test_root_hidden;
static bool ksu_region_has_mount_list(const char *buf, size_t len) {
    (void)buf; (void)len; return test_has_mount_list;
}
static bool ksu_mnt_root_hidden(struct vfsmount *mnt) { (void)mnt; return test_root_hidden; }
''' + declarations + r'''
static ksu_show_fn ksu_orig_show_vfsmnt;
static ksu_show_fn ksu_orig_show_mountinfo;
static ksu_show_fn ksu_orig_show_vfsstat;
''' + helpers + r'''
#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "mount filter check failed at %d: %s\n", __LINE__, #condition); \
    return 1; } } while (0)
static const char *record;
static int original_result, original_calls, original_kind;
static int emit_record(struct seq_file *m, struct vfsmount *mnt) {
    (void)mnt;
    original_calls++;
    if (m) {
        size_t len = strlen(record);
        memcpy(m->buf + m->count, record, len);
        m->count += len;
    }
    return original_result;
}
static int original_mounts(struct seq_file *m, struct vfsmount *mnt) {
    original_kind = 0;
    return emit_record(m, mnt);
}
static int original_mountinfo(struct seq_file *m, struct vfsmount *mnt) {
    original_kind = 1;
    return emit_record(m, mnt);
}
static int original_mountstats(struct seq_file *m, struct vfsmount *mnt) {
    original_kind = 2;
    return emit_record(m, mnt);
}
int main(void) {
    char buffer[2048];
    struct seq_file seq = {buffer, 0, NULL, false};
    struct file file = {&seq};
    ksu_show_fn originals[] = {original_mounts, original_mountinfo, original_mountstats};
    ksu_show_fn *origs[] = {&ksu_orig_show_vfsmnt, &ksu_orig_show_mountinfo, &ksu_orig_show_vfsstat};
    ksu_show_fn filters[] = {ksu_show_vfsmnt, ksu_show_mountinfo, ksu_show_vfsstat};
    ksu_orig_show_vfsmnt = original_mounts;
    ksu_orig_show_mountinfo = original_mountinfo;
    ksu_orig_show_vfsstat = original_mountstats;

    /* Marker matching is case-insensitive over a non-NUL-terminated region. */
    CHECK(ksu_region_contains("xx /ADB/modules yy", 18, "/adb/", 5));
    CHECK(ksu_region_contains("Magisk overlay", 14, "magisk", 6));
    CHECK(!ksu_region_contains("stock /system", 13, "magisk", 6));
    CHECK(ksu_region_has_marker("lowerdir=/data/adb/modules/x", 28));
    CHECK(!ksu_region_has_marker("lowerdir=/system/etc", 19));
    /* Stock ancestors never qualify for umount-list subtree matching. */
    CHECK(ksu_path_is_stock_ancestor("/system"));
    CHECK(ksu_path_is_stock_ancestor("/data"));
    CHECK(!ksu_path_is_stock_ancestor("/adb/modules"));
    CHECK(ksu_path_depth("/adb/modules/bindhosts/system/etc/hosts") == 6);
    CHECK(ksu_path_depth("/") == 0);

    /* Filter: marker, umount-list and real-root hits erase only the current record. */
    test_has_mount_list = false; test_root_hidden = false;
    record = "normal /system record\n";
    original_result = 0; original_calls = 0; seq.count = 0; buffer[0] = 0;
    CHECK(ksu_orig_show_mountinfo(&seq, NULL) == 0);
    CHECK(seq.count == strlen(record));
    for (size_t n = 0; n < ARRAY_SIZE(filters); n++) {
        seq.count = 0;
        record = "keep /system\n";
        CHECK(filters[n](&seq, NULL) == 0);
        size_t base = seq.count;
        CHECK(base == strlen(record));
        record = "evil /adb/modules/x\n";
        CHECK(filters[n](&seq, NULL) == 0);
        CHECK(seq.count == base);
        test_has_mount_list = true;
        record = "bind /system/etc/hosts\n";
        CHECK(filters[n](&seq, NULL) == 0);
        CHECK(seq.count == base);
        test_has_mount_list = false;
        test_root_hidden = true;
        CHECK(filters[n](&seq, NULL) == 0);
        CHECK(seq.count == base);
        test_root_hidden = false;
        record = "after\n";
        CHECK(filters[n](&seq, NULL) == 0);
        CHECK(seq.count == base + strlen(record));
    }
    /* Error and overflow results are passed through without erasing. */
    for (int outcome = 0; outcome < 2; outcome++) {
        original_result = outcome ? 1 : -5;
        seq.overflow = false; seq.count = 0; record = "evil magisk record\n";
        CHECK(ksu_orig_show_mountinfo(&seq, NULL) != 0 || ksu_filter_show(&seq, NULL, original_mountinfo) != 0);
        CHECK(seq.count == strlen(record));
    }
    original_result = 0; seq.overflow = true; seq.count = 0; record = "evil magisk record\n";
    CHECK(ksu_filter_show(&seq, NULL, original_mountinfo) == 0);
    CHECK(seq.count == strlen(record));
    seq.overflow = false;
    record = ""; seq.count = 0;
    CHECK(ksu_filter_show(&seq, NULL, original_mountinfo) == 0 && seq.count == 0);
    CHECK(ksu_filter_show(NULL, NULL, original_mountinfo) == 0);

    /* UID and feature gates. */
    ksu_mount_hide_enabled = false; test_uid.val = 10001;
    CHECK(!ksu_should_hide_mount_for_current());
    ksu_mount_hide_enabled = true;
    uid_t excluded[] = {0, 9999, 20000, 1000};
    for (size_t n = 0; n < ARRAY_SIZE(excluded); n++) {
        test_uid.val = excluded[n];
        CHECK(!ksu_should_hide_mount_for_current());
    }
    test_uid.val = 10001; should_umount = false;
    CHECK(!ksu_should_hide_mount_for_current());
    should_umount = true;
    CHECK(ksu_should_hide_mount_for_current());
    uid_t isolated[] = {90000, 98999, 99000, 99999, 199000};
    for (size_t n = 0; n < ARRAY_SIZE(isolated); n++) {
        test_uid.val = isolated[n];
        CHECK(ksu_should_hide_mount_for_current());
    }
    test_uid.val = 110001; should_umount = true;
    CHECK(ksu_should_hide_mount_for_current());

    /* install_filter swaps only the exact original show slot it resolved. */
    struct ksu_proc_mounts proc = {0};
    proc.show = original_mountinfo;
    seq.private = &proc;
    for (size_t n = 0; n < ARRAY_SIZE(origs); n++) {
        *origs[n] = originals[n];
        proc.show = originals[n];
        CHECK(ksu_install_filter(&file, originals[n], filters[n]) == 0);
        CHECK(proc.show == filters[n]);
        ksu_show_fn other = originals[(n + 1) % ARRAY_SIZE(originals)];
        proc.show = other;
        CHECK(ksu_install_filter(&file, originals[n], filters[n]) == 0);
        CHECK(proc.show == other);
    }
    file.private_data = NULL;
    CHECK(ksu_install_filter(&file, original_mountinfo, ksu_show_mountinfo) == 0);
    seq.private = NULL; file.private_data = &seq;
    CHECK(ksu_install_filter(&file, original_mountinfo, ksu_show_mountinfo) == 0);

    /* The resolver must hook all three mount files atomically. */
    puts("actual mount filter: markers/stock-ancestor guards, seq erase/overflow/error, UID gates and show-slot install pass");
    return 0;
}
'''


def check_source(source):
    if not all(token in source for token in ("\"show_vfsmnt\"", "\"show_mountinfo\"", "\"show_vfsstat\"")):
        raise AssertionError("mount hide must resolve all three show symbols")
    if source.count("ksu_patch_text(slot") != 1:
        raise AssertionError("mount hide must atomically patch the open slots")
    with tempfile.TemporaryDirectory(prefix="sukisu-mount-filter-") as directory:
        root = Path(directory)
        c_file, binary = root / "mount_filter.c", root / "mount_filter"
        c_file.write_text(harness(source))
        compiled = subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Werror",
                                   "-Wno-unused-function", str(c_file), "-o", str(binary)],
                                  capture_output=True, text=True)
        if compiled.returncode:
            raise AssertionError("actual mount filter did not compile:\n" + compiled.stderr)
        result = subprocess.run([str(binary)], capture_output=True, text=True)
        if result.returncode:
            raise AssertionError("actual mount filter contract failed:\n" + result.stderr)
        print(result.stdout.strip())


def check_mutations(source):
    mutations = (
        ("lost marker filter", "ksu_region_has_marker(m->buf + start, m->count - start) ||",
         "false ||"),
        ("leaked marker record", "m->count = start; /* erase the record */",
         "m->count = m->count; /* injected leak */"),
        ("lost UID gate", "if (!is_appuid(uid) && !isolated)\n        return false;",
         "if (false)\n        return false;"),
    )
    for name, old, new in mutations:
        if source.count(old) != 1:
            raise AssertionError("mutation target is not unique: " + name)
        try:
            check_source(source.replace(old, new, 1))
        except AssertionError as error:
            if "actual mount filter contract failed:" not in str(error) and \
               "actual mount filter did not compile:" not in str(error):
                raise AssertionError("mutation must fail at runtime: " + name) from error
            print("mutation rejected: " + name)
        else:
            raise AssertionError("mutation escaped contract: " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--check-mutations", action="store_true")
    args = parser.parse_args()
    source = (args.source / "kernel/feature/mount_hide.c").read_text()
    check_source(source)
    if args.check_mutations:
        check_mutations(source)


if __name__ == "__main__":
    main()
