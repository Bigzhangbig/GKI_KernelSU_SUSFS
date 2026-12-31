"""Fetch the source pins recorded by the successful K50 build."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

delivery = Path(__file__).parent
workspace = Path(sys.argv[1])
kernel_dir = workspace / "android12-5.10-209"
target = json.loads((delivery / "base-release-target.json").read_text())
projects = []
for project in ET.parse(delivery / "gki-input-manifest.xml").findall("project"):
    name = project.attrib["name"]
    projects.append((
        kernel_dir / project.get("path", name),
        "https://android.googlesource.com/" + name,
        project.attrib["revision"],
    ))
projects.extend([
    (kernel_dir / "KernelSU", "https://git.nya.shirkneko.top:20003/shirkneko/SukiSU.git", target["kernelsu_commit"]),
    (workspace / "susfs4ksu", "https://gitlab.com/simonpunk/susfs4ksu.git", target["susfs_commit"]),
    (workspace / "SukiSU_patch", "https://github.com/SukiSU-Nova/SukiSU_patch.git", target["patch_commit"]),
    (workspace / "AnyKernel3", "https://github.com/WildKernels/AnyKernel3.git", target["anykernel_commit"]),
])


def verify_head(path, revision):
    actual = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
    if actual != revision:
        raise RuntimeError(f"{path}: expected {revision}, got {actual}")
    print(f"READY {path.relative_to(workspace)} {actual}", flush=True)


def fetch(project):
    path, remote, revision = project
    path.mkdir(parents=True, exist_ok=True)
    git = ["git", "-C", str(path)]
    if not (path / ".git").exists():
        subprocess.run([*git, "init", "-q"], check=True)
    for attempt in range(3):
        try:
            if subprocess.run([*git, "cat-file", "-e", revision + "^{commit}"],
                              stderr=subprocess.DEVNULL).returncode:
                subprocess.run([*git, "-c", "http.version=HTTP/1.1", "fetch", "--depth=1",
                                "--no-tags", remote, revision], check=True, timeout=360)
            subprocess.run([*git, "checkout", "-q", "--detach", revision], check=True, timeout=180)
            verify_head(path, revision)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(f"FETCH {path.name} attempt {attempt + 1}: {exc}", flush=True)
    raise RuntimeError(f"Unable to get {path} at {revision}")


if "--verify" in sys.argv[2:]:
    for path, _, sha in projects:
        verify_head(path, sha)
else:
    with ThreadPoolExecutor(max_workers=7) as pool:
        futures = {path: pool.submit(fetch, (path, remote, sha)) for path, remote, sha in projects}
        failures = [str(path) for path, future in futures.items() if future.exception() is not None]
        if failures:
            raise SystemExit("Missing inputs: " + ", ".join(failures))
