"""Only local, comparable change evidence may skip watcher body reads."""

from ENGINE_STUDIO_C200.LIBRARIES.FILE_ADAPTER_C210._checkpoint_evidence import (
    VersionEvidence,
    _linux_mount,
)


def test_linux_mount_evidence_requires_exact_deepest_mount_and_device():
    records = (
        b"1 0 8:0 / / rw - ext4 /dev/sda rw\n"
        b"2 1 0:39 / /project\\040data rw - virtiofs share rw\n"
        b"3 2 8:1 / /project\\040data/local rw - xfs /dev/sdb rw\n"
    )
    assert _linux_mount(b"/project data/a.md", "0:39", records) == "virtiofs"
    assert _linux_mount(b"/project data/local/a.md", "8:1", records) == "xfs"
    assert _linux_mount(b"/project data/locality/a.md", "8:1", records) is None
    assert _linux_mount(b"/project data-x/a.md", "8:0", records) == "ext4"
    conflicting = (
        records + b"4 2 0:33 / /project\\040data/local rw - nfs source rw\n"
    )
    assert (
        _linux_mount(b"/project data/local/a.md", "8:1", conflicting) is None
    )
    assert _linux_mount(b"/project data/local/a.md", "8:1", b"partial") is None


def test_version_evidence_rejects_recent_tokens_and_other_devices():
    evidence = VersionEvidence(device=7, observed_ns=50, minimum_age_ns=10)
    assert evidence.trusts((7, 10, 12, 13, 40))
    assert not evidence.trusts((7, 10, 12, 13, 41))
    assert not evidence.trusts((8, 10, 12, 13, 40))
    assert not evidence.trusts((7, 0, 12, 13, 0))
