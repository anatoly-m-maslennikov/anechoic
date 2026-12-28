"""Pair recognized failure patterns with cases that lose the obligation."""

import ast
import unittest
from textwrap import dedent

from LAYER_1_TEST_GATES_C96.failure_delivery import (
    failure_delivery__shared as delivery,
)
from LAYER_1_TEST_GATES_C96.failure_paths import (
    hidden_failures__shared as gate,
)


def rules(source):
    return {
        rule
        for _, _, rule, _, _ in gate.source_findings(ast.parse(dedent(source)))
    }


_REFUSAL = """
from starlette.responses import JSONResponse

def invoke():
    try:
        return operation()
    except ValueError:
        return JSONResponse({"error": "invalid input"}, status_code=422)
"""

_NONEMPTY = """
import errno
import os as filesystem

def prune(fd, name):
    try:
        filesystem.rmdir(name, dir_fd=fd)
    except OSError as error:
        if error.errno != errno.ENOTEMPTY:
            raise
        return 0
    return 1
"""

_MKDIR = """
import os

def ensure(fd, names):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    for name in names:
        try:
            os.mkdir(name, dir_fd=fd)
        except FileExistsError:
            pass
        child = os.open(name, flags, dir_fd=fd)
"""

_SHUTDOWN = """
from subprocess import Popen, TimeoutExpired

def shutdown(command):
    child = Popen(command)
    try:
        return child.wait(timeout=1)
    except TimeoutExpired:
        child.kill()
        return child.wait(timeout=1)
"""

_PARSE = """
from ast import literal_eval
from json import JSONDecodeError, loads

def recognize():
    try:
        return loads("(1, 2)")
    except JSONDecodeError:
        return literal_eval("(1, 2)")
"""


class ReviewedFailurePatternTests(unittest.TestCase):
    def _refusal(self, old, new):
        self.assertFalse(rules(_REFUSAL))
        self.assertEqual(
            rules(_REFUSAL.replace(old, new)),
            {"alternate_return_after_exception"},
        )

    def test_http_refusal_with_success_status(self):
        self._refusal("status_code=422", "status_code=200")

    def test_http_refusal_with_empty_error(self):
        self._refusal('"invalid input"', '""')

    def test_http_refusal_with_shadowed_error_key(self):
        self._refusal(
            '{"error": "invalid input"}',
            '{"error": "declined", "error": None}',
        )

    def test_http_refusal_with_unknown_response_constructor(self):
        self._refusal("def invoke():", "def invoke(JSONResponse):")

    def _removal(self, old, new):
        self.assertFalse(rules(_NONEMPTY))
        self.assertEqual(
            rules(_NONEMPTY.replace(old, new)), {"fallback_after_exception"}
        )

    def test_nonempty_removal_requires_nonempty_error(self):
        self._removal("errno.ENOTEMPTY", "errno.EACCES")

    def test_nonempty_removal_requires_rmdir(self):
        self._removal("filesystem.rmdir", "filesystem.unlink")

    def test_nonempty_removal_requires_reraising_other_errors(self):
        self._removal("raise\n", "pass\n")

    def test_nonempty_removal_requires_resolved_exception(self):
        self._removal("def prune(fd, name):", "def prune(fd, name, OSError):")

    def _mkdir(self, old, new):
        self.assertFalse(rules(_MKDIR))
        self.assertEqual(rules(_MKDIR.replace(old, new)), {"empty_handler"})

    def test_mkdir_requires_nofollow(self):
        self._mkdir(" | os.O_NOFOLLOW", "")

    def test_mkdir_requires_same_name(self):
        self._mkdir("os.open(name, flags", "os.open(other, flags")

    def test_mkdir_requires_same_dir_fd(self):
        self._mkdir("os.open(name, flags, dir_fd=fd)", "os.open(name, flags)")

    def test_mkdir_requires_specific_exception(self):
        self._mkdir("except FileExistsError:", "except OSError:")

    def test_mkdir_rejects_dir_fd_changed_in_finally(self):
        self._mkdir(
            "        child = os.open",
            "        finally:\n            fd = other\n        child = os.open",
        )

    def test_mkdir_requires_verified_arguments(self):
        self._mkdir("os.mkdir(name, dir_fd=fd)", "os.mkdir(name, **settings)")

    def _shutdown(self, old, new):
        self.assertFalse(rules(_SHUTDOWN))
        self.assertEqual(
            rules(_SHUTDOWN.replace(old, new)), {"retry_after_exception"}
        )

    def test_subprocess_cleanup_requires_resolved_factory(self):
        self._shutdown("child = Popen(command)", "child = factory(command)")

    def test_subprocess_cleanup_must_kill_same_child(self):
        self._shutdown("child.kill()", "other.kill()")

    def test_subprocess_cleanup_cannot_replace_child(self):
        self._shutdown("child.kill()", "child = Popen(command)")

    def test_subprocess_cleanup_requires_specific_exception(self):
        self._shutdown("except TimeoutExpired:", "except Exception:")

    def _parse(self, old, new):
        self.assertEqual(rules(_PARSE), {"parser_alternative"})
        self.assertEqual(
            rules(_PARSE.replace(old, new)),
            {"alternate_return_after_exception"},
        )

    def test_parser_alternative_requires_same_input(self):
        self._parse('literal_eval("(1, 2)")', 'literal_eval("(3, 4)")')

    def test_parser_alternative_requires_known_parser(self):
        self._parse("def recognize():", "def recognize(literal_eval):")

    def test_parser_alternative_excludes_other_operations(self):
        self._parse("return literal_eval", "write(); return literal_eval")

    def test_parser_alternative_requires_specific_exception(self):
        self._parse("except JSONDecodeError:", "except Exception:")

    def test_replayed_assignment_and_new_operation(self):
        replay = """
        def execute(resource):
            try:
                result = write(resource, strict=True)
                return result
            except Conflict:
                outcome = write(resource, strict=False)
                return outcome
        """
        self.assertEqual(rules(replay), {"retry_after_exception"})
        self.assertFalse(
            rules(
                replay.replace(
                    "write(resource, strict=False)", "reject(resource)"
                )
            )
        )
        self.assertFalse(
            rules(
                replay.replace("write(resource, strict=False)", "write(other)")
            )
        )

    def test_diagnostic_consumer_identifies_the_same_original_input(self):
        code = """
        def filter_lines(lines):
            output = []
            for line in lines:
                if parse(line) is not None:
                    emit_parsed(line)
                else:
                    output.append(line)
            return output
        """
        sites = list(
            delivery.fallback_consumers.sites(
                "parser.py", ast.parse(dedent(code))
            )
        )
        self.assertEqual(len(sites), 1)
        self.assertEqual(sites[0][3], {"parse"})
        self.assertIn("original input", sites[0][2])
        changed = code.replace(
            "output.append(line)", 'output.append("unavailable")'
        )
        self.assertFalse(
            list(
                delivery.fallback_consumers.sites(
                    "parser.py", ast.parse(dedent(changed))
                )
            )
        )
