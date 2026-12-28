"""Recognize explicit Python timeout expressions."""

import ast
import socketserver
import tokenize

from .encapsulation_bindings import bound_names, scope_nodes
from .source_inventory__shared import ROOT

_POSITIONAL_TIMEOUTS = {
    "asyncio.timeout": 0,
    "asyncio.timeout_at": 0,
    "asyncio.wait_for": 1,
    "select.select": 3,
    "signal.alarm": 0,
    "signal.setitimer": 1,
    "socket.create_connection": 1,
    "socket.setdefaulttimeout": 0,
    "urllib.request.urlopen": 2,
}
_CLOCKS = {"time.monotonic", "time.perf_counter", "monotonic", "perf_counter"}
_DURATION_NAMES = (
    "timeout",
    "deadline",
    "time_limit",
    "max_wait",
    "_timeout_seconds",
    "_deadline_seconds",
)


def _runtime_timeout_keys():
    source = ROOT / "ENGINE_STUDIO_C200/LIBRARIES/_timeout_settings.py"
    model = next(
        node
        for node in ast.parse(source.read_text(encoding="utf-8")).body
        if isinstance(node, ast.ClassDef) and node.name == "TimeoutSettings"
    )
    return {
        field.target.id.removesuffix("_seconds")
        for field in model.body
        if isinstance(field, ast.AnnAssign)
        and isinstance(field.target, ast.Name)
        and field.target.id.endswith("_seconds")
    }


_TIMEOUT_KEYS = _runtime_timeout_keys()


def _timeout_name(name):
    return name.startswith("timeout_") or name.endswith(_DURATION_NAMES)


def _imports(tree):
    imports = {
        alias.asname or alias.name: f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and not node.level
        for alias in node.names
    }
    imports.update(
        (alias.asname, alias.name)
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.asname is not None
    )
    return imports


def _number(node):
    if isinstance(node, ast.Constant):
        return type(node.value) in (int, float)
    if isinstance(node, ast.UnaryOp):
        return _number(node.operand)
    if isinstance(node, ast.BinOp):
        return _number(node.left) and _number(node.right)
    return False


def _time_limit_arguments(call, imports):
    written = ast.unparse(call.func)
    first, dot, suffix = written.partition(".")
    api = imports.get(first, first) + dot + suffix
    name = api.rsplit(".", 1)[-1]
    if name in {"changes", "BaseObserver"}:
        return
    if name in {"runtime_timeout", "runtime_deadline"} and call.args:
        key = call.args[0]
        if isinstance(key, ast.Constant) and key.value not in _TIMEOUT_KEYS:
            yield key, f"unknown runtime timeout key {key.value!r}"
    cli_timeout = name == "add_argument" and any(
        isinstance(arg, ast.Constant)
        and isinstance(arg.value, str)
        and arg.value.startswith("--")
        and _timeout_name(arg.value[2:].replace("-", "_"))
        for arg in call.args
    )
    for item in call.keywords:
        phase = name == "Timeout" and item.arg in {
            "connect",
            "read",
            "write",
            "pool",
        }
        if (
            item.arg
            and (
                phase
                or _timeout_name(item.arg)
                or (cli_timeout and item.arg == "default")
            )
            and _number(item.value)
        ):
            yield item.value, f"{written} {item.arg}"
    index = (
        0 if name in {"join", "settimeout"} else _POSITIONAL_TIMEOUTS.get(api)
    )
    if index is None or len(call.args) <= index:
        return
    duration = call.args[index]
    if (
        api == "signal.alarm"
        and isinstance(duration, ast.Constant)
        and duration.value == 0
    ):
        return
    if _number(duration):
        yield duration, f"{written} argument"


def _assigned_limit(node):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    value = node.value
    if value is None:
        return
    for target in targets:
        name = ast.unparse(target).rsplit(".", 1)[-1]
        if not _timeout_name(name.casefold()):
            continue
        if _number(value):
            yield value, name
        if isinstance(value, ast.BinOp):
            yield from _clock_limit(value)


def _clock_limit(node):
    if not isinstance(node.op, ast.Add):
        return
    for clock, duration in ((node.left, node.right), (node.right, node.left)):
        if (
            isinstance(clock, ast.Call)
            and ast.unparse(clock.func) in _CLOCKS
            and _number(duration)
        ):
            yield duration, "computed deadline"


def _default_limits(arguments):
    positional = [*arguments.posonlyargs, *arguments.args]
    defaults = zip(
        positional[len(positional) - len(arguments.defaults) :],
        arguments.defaults,
    )
    for argument, value in (
        *defaults,
        *zip(arguments.kwonlyargs, arguments.kw_defaults),
    ):
        if (
            value is not None
            and _timeout_name(argument.arg)
            and _number(value)
        ):
            yield value, argument.arg


def _dict_limits(node):
    for key, value in zip(node.keys, node.values, strict=True):
        if (
            isinstance(key, ast.Constant)
            and isinstance(key.value, str)
            and _timeout_name(key.value)
            and _number(value)
        ):
            yield value, key.value


_STREAM_SERVERS = {"TCPServer", "UnixStreamServer"}
_SERVER_FIELDS = set(dir(socketserver.TCPServer)) | {
    "socket",
    "server_address",
    "RequestHandlerClass",
}
_TRANSPORT_HOOKS = {"__init__", "server_bind", "server_close"}


def _module_binding(tree, name):
    """Resolve only an unambiguous top-level definition or import."""
    matches = []
    for node in ast.walk(tree):
        names = (node.arg,) if isinstance(node, ast.arg) else bound_names(node)
        if "*" in names:
            return None
        if name in names:
            matches.append(node)
    if len(matches) == 1 and matches[0] in tree.body:
        return matches[0]
    return None


def _imported_name(binding, name):
    return next(
        (
            item.name
            for item in binding.names
            if (item.asname or item.name) == name
        ),
        None,
    )


def _name_references(scope, name):
    return {
        node
        for node in ast.walk(scope)
        if isinstance(node, ast.Name)
        and node.id == name
        or isinstance(node, (ast.Global, ast.Nonlocal))
        and name in node.names
    }


def _base_name(base):
    return base.value if isinstance(base, ast.Attribute) else base


def _stdlib_listener(tree, base, path):
    name = _base_name(base)
    if not isinstance(name, ast.Name) or _shadowed_socketserver(path):
        return False
    base_uses = {
        _base_name(item)
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        for item in node.bases
    }
    if _name_references(tree, name.id) - base_uses:
        return False
    binding = _module_binding(tree, name.id)
    if binding is None or binding.lineno >= base.lineno:
        return False
    if isinstance(base, ast.Attribute) and isinstance(binding, ast.Import):
        return (
            base.attr in _STREAM_SERVERS
            and _imported_name(binding, name.id) == "socketserver"
        )
    return (
        isinstance(base, ast.Name)
        and isinstance(binding, ast.ImportFrom)
        and binding.level == 0
        and binding.module == "socketserver"
        and _imported_name(binding, name.id) in _STREAM_SERVERS
    )


def _shadowed_socketserver(path):
    return path is not None and any(
        (directory / name).exists()
        for directory in (path.parent, ROOT)
        for name in ("socketserver.py", "socketserver")
    )


def _hook_accesses(method, receiver):
    for node in ast.walk(method):
        if not isinstance(node, ast.Attribute):
            continue
        if (
            isinstance(node.value, ast.Name)
            and node.value.id == receiver
            and node.attr not in _SERVER_FIELDS
            and not node.attr.startswith("__")
        ):
            yield node.value
        if isinstance(node.value, ast.Call) and (
            node.attr == method.name and ast.unparse(node.value) == "super()"
        ):
            yield node.value.func


def _transport_hook(method):
    """Transport hooks may use custom fields and delegate to the same hook."""
    match method:
        case ast.Pass() | ast.Expr(value=ast.Constant(value=str())):
            return True
        case ast.FunctionDef(name=name, decorator_list=[]) if (
            name in _TRANSPORT_HOOKS
        ):
            args = method.args.posonlyargs + method.args.args
            if args:
                receiver = args[0].arg
                references = _name_references(method, receiver) | (
                    _name_references(method, "super")
                )
                return not references.difference(
                    _hook_accesses(method, receiver)
                )
    return False


def _sibling_class(binding, alias, path):
    module = binding.module
    if (
        path is None
        or binding.level != 1
        or not (module and module.isidentifier())
    ):
        return None
    name = _imported_name(binding, alias)
    sibling = path.with_name(module + ".py")
    if (
        name is None
        or sibling.with_suffix("").exists()
        or not sibling.is_file()
    ):
        return None
    if sibling.resolve() != sibling:
        return None
    try:
        with tokenize.open(sibling) as file:
            return ast.parse(file.read(), filename=str(sibling)), name, sibling
    except OSError, SyntaxError, ValueError:
        return None


def _constructor_only(tree, name):
    constructors = {
        node.func for node in ast.walk(tree) if isinstance(node, ast.Call)
    }
    return not _name_references(tree, name) - constructors


def _reads_timeout(tree):
    return any(
        isinstance(node, ast.Attribute)
        and node.attr == "timeout"
        and isinstance(node.ctx, ast.Load)
        for node in ast.walk(tree)
    )


def _listener_class(tree, factory, path):
    if not isinstance(factory, ast.Name) or not _constructor_only(
        tree, factory.id
    ):
        return False
    if _reads_timeout(tree):
        return False
    declaration = _module_binding(tree, factory.id)
    if declaration is None or declaration.lineno >= factory.lineno:
        return False
    if isinstance(declaration, ast.ImportFrom):
        sibling = _sibling_class(declaration, factory.id, path)
        if sibling is None:
            return False
        tree, name, path = sibling
        if not _constructor_only(tree, name) or _reads_timeout(tree):
            return False
        declaration = _module_binding(tree, name)
    return _inherited_listener(tree, declaration, path)


def _inherited_listener(tree, declaration, path):
    return (
        isinstance(declaration, ast.ClassDef)
        and not declaration.decorator_list
        and not declaration.keywords
        and len(declaration.bases) == 1
        and _stdlib_listener(tree, declaration.bases[0], path)
        and all(map(_transport_hook, declaration.body))
    )


def _request_receivers(body, name):
    for node in scope_nodes(body):
        if not isinstance(node, ast.Expr) or not isinstance(
            node.value, ast.Call
        ):
            continue
        call = node.value
        if (
            not call.args
            and not call.keywords
            and (
                isinstance(call.func, ast.Attribute)
                and ast.unparse(call.func) == f"{name}.handle_request"
            )
        ):
            yield call.func.value


def _timeout_target(assignment):
    if not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1:
        return None
    target = assignment.targets[0]
    if (
        isinstance(target, ast.Attribute)
        and target.attr == "timeout"
        and (
            isinstance(assignment.value, ast.Constant)
            and type(assignment.value.value) in (int, float)
        )
    ):
        return target
    return None


def _cadence_assignment(tree, scope, block, path):
    """The with-bound receiver must not be rebound, inspected, or passed on."""
    if len(block.items) != 1:
        return None
    item = block.items[0]
    assignment, *rest = block.body
    binding, call = item.optional_vars, item.context_expr
    if not isinstance(binding, ast.Name) or not isinstance(call, ast.Call):
        return None
    target = _timeout_target(assignment)
    if target is None or ast.unparse(target.value) != binding.id:
        return None
    uses = set(_request_receivers(rest, binding.id))
    if (
        uses
        and _name_references(scope, binding.id)
        == uses | {binding, target.value}
        and _listener_class(tree, call.func, path)
    ):
        return assignment
    return None


def _cadence_assignments(tree, path):
    for scope in ast.walk(tree):
        if not isinstance(
            scope, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        for block in scope_nodes(scope.body):
            if isinstance(block, ast.With):
                assignment = _cadence_assignment(tree, scope, block, path)
                if assignment is not None:
                    yield assignment


def _violations(tree, *, path=None):
    imports = _imports(tree)
    cadence = set(_cadence_assignments(tree, path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _time_limit_arguments(node, imports)
        elif (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and node not in cadence
        ):
            yield from _assigned_limit(node)
        elif isinstance(node, ast.Dict):
            yield from _dict_limits(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield from _default_limits(node.args)
