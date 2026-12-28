"""A real C211 setup commit with a foreign owner label must not open the watcher."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ENGINE_STUDIO_C200.LIBRARIES.schema_setup.schema_setup__shared import (
    OwnerSetupReceipt,
)

from ..test_support.live_owner.live_project_owner__shared import (
    LiveProjectOwner,
)
from ._live_fixture import selected


def check_foreign_setup_receipt(binary):
    with TemporaryDirectory(prefix="c201-owner-", dir="/tmp") as name:
        admission, _, calls, _ = selected(binary, Path(name).resolve())
        watchers = []
        catalog = admission.catalog
        assert callable(catalog)

        def foreign_catalog(adapter, writer, mode, invocation):
            receipt = catalog(adapter, writer, mode, invocation)
            assert isinstance(receipt, OwnerSetupReceipt)
            return replace(receipt, owner="C217")

        owner = LiveProjectOwner(
            replace(admission, catalog=foreign_catalog),
            watcher_factory=lambda *roots: watchers.append(roots),
        )
        try:
            try:
                owner.start("fresh", "wrong-owner", "g1")
            except RuntimeError as error:
                assert "expected owner receipt" in str(error)
            else:
                raise AssertionError(
                    "Foreign owner receipt started the Runtime"
                )
            assert (
                calls == ["fresh"] and not watchers and owner.staging is None
            )
            assert (
                owner.process is not None and owner.process.poll() is not None
            )
        finally:
            owner.stop()
