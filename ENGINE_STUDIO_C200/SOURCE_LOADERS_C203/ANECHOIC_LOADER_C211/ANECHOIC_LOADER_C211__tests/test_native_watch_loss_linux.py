"""Linux kernel overflow → C211 reconciliation → durable native STG."""

import os
import sys
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._registration import (
    AdmittedProject,
    ProjectRegistrations,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._types import (
    PipelineReply,
    WatcherAdmission,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211._watcher import (
    ProjectWatcher,
)
from ENGINE_STUDIO_C200.SOURCE_LOADERS_C203.ANECHOIC_LOADER_C211.ANECHOIC_LOADER_C211__tests.c211_process import (
    check,
)


@unittest.skipUnless(
    sys.platform == "linux" and os.environ.get("C211_TEST_C202"),
    "requires Linux and native C202",
)
class NativeLinuxWatchLoss(unittest.TestCase):
    def test_kernel_loss_reconciles_once_from_committed_raw_generation(self):
        capacity = int(
            Path("/proc/sys/fs/inotify/max_queued_events").read_text()
        )
        maximum = (
            1_048_576
            if os.environ.get("C210_TEST_LARGE_INOTIFY_QUEUE") == "1"
            else 65_536
        )
        if not 1 <= capacity <= maximum:
            self.skipTest(
                "native fixture bounds the maximum number of filesystem events"
            )

        def run(
            root,
            scope,
            rows,
            adapter,
            writer,
            statement,
            batch,
            _sock,
            _via,
            server,
            *,
            checkpoint_reader,
        ):
            control = root / "control"
            control.mkdir()
            carrier = control / "AN-S-1.md"
            carrier.write_text("---\nid: test\n---\nbefore\n")
            churn = (control / "a.tmp", control / "b.tmp")
            for path in churn:
                path.touch()
            project = AdmittedProject(
                str(control),
                "manifest",
                WatcherAdmission(scope, "linux", (str(control),)),
                server,
                adapter,
                writer,
                statement,
                batch,
                checkpoint_reader=checkpoint_reader,
            )
            watcher = ProjectWatcher("linux")
            entered, release, overflow = Event(), Event(), Event()
            schedule = watcher._observer.schedule

            def slow_schedule(directory, emit, *, recursive, loss_aware):
                def intercept(event):
                    if (
                        recursive
                        and event.event_type == "created"
                        and event.src_path.endswith(b"/hold.tmp")
                    ):
                        entered.set()
                        release.wait(45)
                    emit(event)
                    if recursive and event.event_type == "overflow":
                        overflow.set()

                return schedule(
                    directory,
                    intercept,
                    recursive=recursive,
                    loss_aware=loss_aware,
                )

            try:
                with patch.object(
                    watcher._observer, "schedule", slow_schedule
                ):
                    owner = ProjectRegistrations(watcher)
                    initial = owner.start(project, "cold", "g1")
                    self.assertIsNotNone(initial.staging.result)
                    (control / "hold.tmp").touch()
                    self.assertTrue(entered.wait(3))
                    for index in range(capacity + 32):
                        os.close(os.open(churn[index % 2], os.O_WRONLY))
                    carrier.write_text("---\nid: test\n---\nafter\n")
                    release.set()
                    self.assertTrue(
                        overflow.wait(35),
                        "Native descriptor did not expose overflow",
                    )
                    (settled,) = owner.drain()
                    self.assertIsInstance(settled.outcome, PipelineReply)
                    assert isinstance(settled.outcome, PipelineReply)
                    commit = settled.outcome.result
                    assert commit is not None
                    self.assertEqual(commit.request.previous_generation, "g1")
                    self.assertTrue(commit.request.reconcile)
                    self.assertEqual(owner.drain(), ())
                    self.assertEqual(
                        rows(
                            "SELECT content,valid_from,valid_until FROM anechoic_loader.stg_atoms ORDER BY valid_from"
                        ),
                        [["before\n", 1, 2], ["after\n", 2, None]],
                    )
                    self.assertEqual(
                        rows(
                            "SELECT changed_generation FROM anechoic_loader.stg_watch_checkpoint WHERE path='.'"
                        ),
                        [[2]],
                    )
                    owner.remove(initial.registration, "stop")
            finally:
                release.set()
                watcher.close()

        check(
            Path(os.environ["C211_TEST_C202"]),
            registration_cases=run,
            raw=True,
            project="linux-overflow",
        )


if __name__ == "__main__":
    unittest.main()
