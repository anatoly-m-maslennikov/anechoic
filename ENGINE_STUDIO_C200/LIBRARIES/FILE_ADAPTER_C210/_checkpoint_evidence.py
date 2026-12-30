"""Local-filesystem evidence for the watcher; unknown mounts require body reads."""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from time import time_ns
from uuid import UUID

_LINUX_LOCAL = frozenset({"ext4", "xfs", "btrfs", "tmpfs"})
_OCTAL_ESCAPE = re.compile(rb"\\([0-7]{3})")


def _linux_mount(path: bytes, device: str, records: bytes) -> str | None:
    selected: list[tuple[bytes, bytes, bytes]] = []
    for line in records.splitlines():
        left, separator, right = line.partition(b" - ")
        mount, volume = left.split(), right.split()
        if not separator or len(mount) < 6 or len(volume) < 3:
            return None
        point = _OCTAL_ESCAPE.sub(lambda m: bytes([int(m[1], 8)]), mount[4])
        if path == point or path.startswith(point.rstrip(b"/") + b"/"):
            selected.append((point, mount[2], volume[0]))
    if not selected:
        return None
    deepest = max(len(point) for point, _, _ in selected)
    choices = {
        (dev, kind) for point, dev, kind in selected if len(point) == deepest
    }
    if len(choices) != 1:
        return None
    ((dev, kind),) = choices
    return os.fsdecode(kind) if dev == device.encode("ascii") else None


def _mac_apfs(root: Path) -> bool:
    # Darwin df -T is a filesystem-type filter, not GNU df's display flag.
    result = subprocess.run(
        ["/bin/df", "-T", "apfs", str(root)],
        capture_output=True,
        timeout=2,
        check=False,
        env={"LC_ALL": "C"},
    )
    lines = result.stdout.splitlines()
    return (
        result.returncode == 0
        and len(lines) == 2
        and lines[0].startswith(b"Filesystem ")
    )


@dataclass(frozen=True, slots=True)
class VersionEvidence:
    device: int
    observed_ns: int
    minimum_age_ns: int
    boot_session: str = ""

    def trusts(self, version: tuple[int, ...]) -> bool:
        dev, inode, _, _, ctime = version
        return (
            dev == self.device
            and inode > 0
            and 0 < ctime <= self.observed_ns - self.minimum_age_ns
        )


def local_version_evidence(root: Path, device: int) -> VersionEvidence | None:
    """Never infer trust for an unknown, network, or translated filesystem."""
    started = time_ns()
    try:
        if root.lstat().st_dev != device:
            return None
        if sys.platform == "linux":
            major_minor = f"{os.major(device)}:{os.minor(device)}"
            mount = _linux_mount(
                os.fsencode(root),
                major_minor,
                Path("/proc/self/mountinfo").read_bytes(),
            )
            if mount in _LINUX_LOCAL:
                # Do not cache a token observed in a Linux coarse timestamp window.
                boot = (
                    Path("/proc/sys/kernel/random/boot_id")
                    .read_text(encoding="ascii")
                    .strip()
                )
                return VersionEvidence(
                    device, started, 1_000_000_000, str(UUID(boot))
                )
        elif sys.platform == "darwin" and _mac_apfs(root):
            boot = (
                subprocess.run(
                    ["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"],
                    capture_output=True,
                    timeout=2,
                    check=True,
                    env={"LC_ALL": "C"},
                )
                .stdout.decode("ascii")
                .strip()
            )
            return VersionEvidence(device, started, 0, str(UUID(boot)))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None
