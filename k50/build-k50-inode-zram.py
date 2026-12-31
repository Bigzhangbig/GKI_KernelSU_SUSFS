"""Rebuild the pinned K50 profile (SukiSU-Nova builtin + SUSFS 2.4.0) with zram/lz4kd."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

from artifact_checks import FUNCTIONS, check_archive, elf_proof, sha256
from config import BuildConfig
from kernel_binary_identity import verify_get_info_identity
from kernel_builder import KernelBuilder
from release_apk import inspect_release_apk
from release_target import LABEL_ASSIGNMENT, load_target_file

OUTPUT = Path(__file__).resolve().parent
ARTIFACTS = OUTPUT / "artifacts"
MANAGER_APK = Path(os.environ.get(
    "MANAGER_APK",
    OUTPUT / "downloads/release-v3.0.1/SukiSU_Nova_v3.0.1_35203-release.apk"))
BASE_COMMIT = "c8051be35821675e3ccda269f7743a3b840d1144"
ZRAM_SETTINGS = {
    "CONFIG_ZSMALLOC": "y",
    "CONFIG_ZRAM": "y",
    "CONFIG_CRYPTO_LZO": "y",
    "CONFIG_ZRAM_DEF_COMP_LZ4KD": "y",
    "CONFIG_CRYPTO_LZ4HC": "y",
    "CONFIG_CRYPTO_LZ4K": "y",
    "CONFIG_CRYPTO_LZ4KD": "y",
    "CONFIG_CRYPTO_842": "y",
    "CONFIG_CRYPTO_LZ4K_OPLUS": "y",
    "CONFIG_ZRAM_WRITEBACK": "y",
}


def config_values(config):
    return {
        match[1]: match[2] or "n"
        for line in config.splitlines()
        if (match := re.fullmatch(r"(?:# )?(CONFIG_\w+)(?:=(.*)| is not set)", line))
    }


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True)


def builtin_source_fingerprint(repo):
    """Hash the pinned builtin kernel/uapi tree, ignoring version label lines."""
    commit = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    listing = subprocess.check_output(
        ["git", "-C", str(repo), "ls-tree", "-r", "-z", "--full-tree", commit])
    records = []
    for item in listing.split(b"\0"):
        if not item:
            continue
        meta, raw_path = item.split(b"\t", 1)
        mode, kind, blob = meta.split(b" ")
        path = raw_path.decode()
        if not (path.startswith("kernel/") or path.startswith("uapi/")):
            continue
        if kind != b"blob":
            continue
        data = subprocess.check_output(
            ["git", "-C", str(repo), "cat-file", "blob", blob.decode()])
        if path in ("kernel/Makefile", "kernel/Kbuild", "kernel/kbuild-config/version.mk"):
            normalized = "\n".join(
                line for line in data.decode().splitlines()
                if not LABEL_ASSIGNMENT.match(line))
            digest = hashlib.sha256(normalized.encode()).hexdigest()
        else:
            digest = hashlib.sha256(data).hexdigest()
        records.append((path, mode.decode(), digest))
    return hashlib.sha256(
        json.dumps(sorted(records), separators=(",", ":")).encode()).hexdigest()


def verify_manager(target):
    """Verify the local CI manager APK bytes, signature, UAPI and identity."""
    if not MANAGER_APK.is_file():
        raise RuntimeError(f"Manager APK is missing: {MANAGER_APK}")
    metadata = inspect_release_apk(
        MANAGER_APK, apksigner=os.environ.get("APKSIGNER", "apksigner"))
    expected = {
        "package": "com.sukisu.nova",
        "version_name": target.tag,
        "version_code": target.manager_version,
        "uapi": target.uapi,
        "certificate_sha256": target.manager_certificate_sha256,
        "sha256": target.apk_sha256,
    }
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise RuntimeError(f"Manager APK {key} mismatch: {metadata.get(key)!r} != {value!r}")
    return metadata


def prepare(builder):
    common = builder.work_dir / "common"
    target = builder.config.target
    fingerprint = builtin_source_fingerprint(builder.work_dir / "KernelSU")
    if fingerprint != target.source_fingerprint:
        raise RuntimeError(
            f"Pinned builtin source fingerprint mismatch: {fingerprint} != {target.source_fingerprint}")
    verify_manager(target)
    for path, revision in (
        (common, builder.config.target.common_commit),
        (builder.work_dir / "KernelSU", builder.config.target.kernelsu_commit),
        (builder.susfs_dir, builder.config.target.susfs_commit),
        (builder.sukisu_patch_dir, builder.config.target.patch_commit),
        (builder.anykernel_dir, builder.config.target.anykernel_commit),
    ):
        builder._assert_git_head(path, revision)
        builder._assert_git_clean(path)

    # The pinned setup script's integration steps, using the already verified
    # source checkout instead of that script's remote git pull.
    drivers = common / "drivers"
    (drivers / "kernelsu").symlink_to("../../KernelSU/kernel")
    with (drivers / "Makefile").open("a") as makefile:
        makefile.write("\nobj-$(CONFIG_KSU) += kernelsu/\n")
    kconfig = drivers / "Kconfig"
    kconfig.write_text(kconfig.read_text().replace('endmenu\n', 'source "drivers/kernelsu/Kconfig"\nendmenu\n'))

    builder.apply_pinned_patch()
    builder.test_pinned_contract()
    builder.apply_susfs_patches()
    builder.apply_sukisu_patches()
    builder.apply_kstat_lifetime_patch()
    builder.apply_kallsyms_hide_patch()
    builder.apply_task_mmu_fixes()
    builder.configure_kernel()
    builder.verify_pinned_sources()

    defconfig = common / "arch/arm64/configs/gki_defconfig"
    if defconfig.read_bytes() != (OUTPUT / "base-gki_defconfig").read_bytes():
        raise RuntimeError("K50 defconfig before the zram change differs from the successful CI build")
    zram = builder.sukisu_patch_dir / "other/zram"
    for source, destination in (
        ("lz4k/include/linux", "include/linux"),
        ("lz4k/lib", "lib"),
        ("lz4k/crypto", "crypto"),
        ("lz4k_oplus", "lib/lz4k_oplus"),
    ):
        shutil.copytree(zram / source, common / destination, dirs_exist_ok=True)
    for name in ("lz4kd.patch", "lz4k_oplus.patch"):
        patch = zram / "zram_patch/5.10" / name
        # The upstream patch also changes the generic module loader. The zram
        # driver and codecs do not require disabling module version checks.
        run("git", "apply", "--check", "--exclude=kernel/module.c", str(patch), cwd=common)
        run("git", "apply", "--exclude=kernel/module.c", str(patch), cwd=common)
    run("git", "diff", "--exit-code", "--", "kernel/module.c", cwd=common)
    with defconfig.open("a") as config:
        config.writelines(f"{key}={value}\n" for key, value in ZRAM_SETTINGS.items())
    builder.configure_kernel_name()
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(defconfig, ARTIFACTS / "gki_defconfig")
    (builder.work_dir / ".zram-prepared").touch()


def package(builder, template_hashes):
    target = builder.config.target
    src = builder.work_dir
    dist = src / "out/android12-5.10/dist"
    fingerprint = builtin_source_fingerprint(src / "KernelSU")
    if fingerprint != target.source_fingerprint:
        raise RuntimeError(
            f"Pinned builtin source fingerprint mismatch: {fingerprint} != {target.source_fingerprint}")
    manager = verify_manager(target)
    provenance_file = OUTPUT / "logs/manager-ci-verification.json"
    provenance = json.loads(provenance_file.read_text()) if provenance_file.is_file() else {}
    built_image = builder.verify_pinned_outputs()
    config = src / "out/android12-5.10/common/.config"
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(config, ARTIFACTS / "kernel.config")
    shutil.copyfile(config, src / "kernel.config")
    shutil.copyfile(built_image, src / "Image")
    shutil.copyfile(built_image, ARTIFACTS / "Image")
    archive = src / target.archive_name
    if not archive.exists():
        builder.create_anykernel_zips()
    image, proof = check_archive(src, target)
    if hashlib.sha256(built_image.read_bytes()).hexdigest() != proof["image_sha256"]:
        raise RuntimeError("Packaged Image differs from the compiled Image")
    if b"com.sukisu.nova" not in image:
        raise RuntimeError("Compiled Image does not contain the verified Manager package name")
    if b"com.sukisu.ultra" in image:
        raise RuntimeError("Compiled Image unexpectedly contains com.sukisu.ultra")
    current_values = config_values(config.read_text())
    required = {**ZRAM_SETTINGS, "CONFIG_ZRAM_DEF_COMP": '"lz4kd"'}
    for key, value in required.items():
        if current_values.get(key) != value:
            raise RuntimeError(f"Missing {key}={value} in Image config")
    base_values = config_values((OUTPUT / "base-kernel.config").read_text())
    if current_values.get("CONFIG_KPM") != "n":
        raise RuntimeError(f"Expected CONFIG_KPM=n, got {current_values.get('CONFIG_KPM')!r}")
    if current_values.get("CONFIG_KSU_DEBUG") != "n":
        raise RuntimeError(f"Expected CONFIG_KSU_DEBUG=n, got {current_values.get('CONFIG_KSU_DEBUG')!r}")
    if current_values.get("CONFIG_KALLSYMS_ALL") != base_values.get("CONFIG_KALLSYMS_ALL"):
        raise RuntimeError(
            f"CONFIG_KALLSYMS_ALL drifted: {base_values.get('CONFIG_KALLSYMS_ALL')!r} -> {current_values.get('CONFIG_KALLSYMS_ALL')!r}")
    config_diff = {
        key: [base_values.get(key), current_values.get(key)]
        for key in sorted(base_values.keys() | current_values.keys())
        if base_values.get(key) != current_values.get(key) and key != "CONFIG_UNUSED_KSYMS_WHITELIST"
    }
    derived = {"CONFIG_842_COMPRESS", "CONFIG_842_DECOMPRESS", "CONFIG_LZ4K_COMPRESS", "CONFIG_LZ4K_DECOMPRESS",
               "CONFIG_LZ4KD_COMPRESS", "CONFIG_LZ4KD_DECOMPRESS", "CONFIG_ZSMALLOC_STAT"}
    extra = {key for key in config_diff
             if key not in required and key not in derived
             and not key.startswith("CONFIG_ZRAM_")
             and not key.startswith("CONFIG_KSU")}
    if extra:
        raise RuntimeError(f"Unrelated kernel config changes: {sorted(extra)}")
    expected_entries = json.loads(template_hashes.read_text())
    with zipfile.ZipFile(archive) as new:
        entries = {
            name: hashlib.sha256(new.read(name)).hexdigest()
            for name in new.namelist()
            if name != "Image"
        }
        if entries != expected_entries:
            raise RuntimeError("AnyKernel3 template differs from the baseline")
    functions, metadata = elf_proof(dist / "vmlinux", image, ARTIFACTS / "symbol-diagnostic.json", FUNCTIONS)
    identity = verify_get_info_identity(
        image, functions[0], metadata, expected_version=target.version,
        expected_uapi=target.uapi, expected_features=target.features,
        expected_full_version=target.full_version)
    symbols = {re.sub(r"(?:\$[0-9a-f]{32}|\.llvm\.\d+)$", "", line.split()[-1])
               for line in (dist / "System.map").read_text().splitlines() if line.split()}
    required_symbols = {"zram_init", "zram_submit_bio", "lz4kd_compress_crypto", "lz4kd_decompress_crypto"}
    if required_symbols - symbols:
        raise RuntimeError(f"Missing linked zram symbols: {required_symbols - symbols}")
    expected_banner = (OUTPUT / "base-linux-release.txt").read_text().strip()
    if proof["linux_release"] != expected_banner:
        raise RuntimeError("Kernel version differs from the K50 baseline")
    name = target.archive_name.replace("-AnyKernel3.zip", "-zram-lz4kd-AnyKernel3.zip")
    shutil.copyfile(archive, ARTIFACTS / name)
    proof.update(base_builder_commit=BASE_COMMIT, pins=target.pins, zram_config=required,
                 zram_symbols=sorted(required_symbols), anykernel_entries_equal=len(entries), config_diff=config_diff,
                 get_info_identity=identity, base_manifest_sha256=sha256(OUTPUT / "gki-input-manifest.xml"),
                 builtin_source_fingerprint=fingerprint,
                 manager_apk=str(MANAGER_APK), manager_metadata=manager,
                 manager_provenance=provenance,
                 ksu_package_name="com.sukisu.nova",
                 backend_version_derivation={
                     "formula": "VERSION_BASE + LOCAL_COUNT + VERSION_OFFSET",
                     "version_base": 30000,
                     "version_offset": 996,
                     "local_count_source": "Forgejo commits?sha=main&limit=1 X-Total-Count at pin time",
                     "local_count": 4211,
                     "computed": 35207,
                     "backend_tag": "v3.0.1",
                     "full_version": "v3.0.1-c8051be3@builtin",
                     "manager_version": 35203,
                     "note": "manager_version is the APK versionCode; backend version is the compiled kernel KSU_VERSION",
                 },
                 linked_functions_match_packaged_image=functions, elf_address_metadata=metadata,
                 scope="Compiled Image and ZIP inspection. Device boot and zram operation were not tested.")
    evidence = json.dumps(proof, indent=2) + "\n"
    (ARTIFACTS / "verification.json").write_text(evidence)
    (src / "binary-proof.json").write_text(evidence)
    (ARTIFACTS / "SHA256SUMS.txt").write_text(f'{proof["archive_sha256"]}  {name}\n')


if __name__ == "__main__":
    target = load_target_file(OUTPUT / "base-release-target.json")
    builder = KernelBuilder(BuildConfig(target), sys.argv[1])
    action = sys.argv[2]
    if action == "prepare":
        prepare(builder)
    elif action == "build":
        if not (builder.work_dir / ".zram-prepared").is_file():
            raise SystemExit("Run prepare before build")
        if not builder.build_kernel():
            raise SystemExit("GKI build failed")
    elif action == "package":
        package(builder, Path(sys.argv[3]))
    else:
        raise SystemExit("Use prepare, build or package")
