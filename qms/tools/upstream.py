# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every change between two rcpchgrowth releases, classed for review (R65).

    s/upstream-diff OLD NEW       a Markdown report of every change, on stdout
    s/upstream-diff --self-test   the 4.6.5 to 4.6.6 upgrade must give its known changes

OLD and NEW are each a version on PyPI or a wheel, or each a directory
holding the rcpchgrowth package, such as a checkout of its repository, to
see a change before it is released. A wheel leaves out files that a checkout
holds, such as tests, so a wheel is not compared with a checkout: to compare
a release with a checkout, use a checkout of the release's tag, which
`git archive TAG | tar -x -C DIR` makes. A version's wheel is downloaded once
into $OPENGROWTH_UPSTREAM (default ~/.cache/opengrowth/upstream) and checked
against the SHA-256 that PyPI gives, or that PINNED gives. Nothing in either
package is run: its Python is parsed, and its tables read as JSON.

Python is compared definition by definition: each function, method, class
attribute, and module-level assignment whose source differs. Each name bound
to a number or a string, in its module or in rcpchgrowth.constants, is first
replaced by its value, and arithmetic on such values worked out, so a
constant renamed, or written as another expression with the same value, is
no change, and a number written to fewer places shows as the change in value
it is. A changed definition is classed by what differs in it:

- value: a number, such as a threshold, an age, or a coefficient;
- text: a string, such as a message the API returns, or a name it matches;
- code: anything else, such as a comparison, a branch, or a call;
- imports: what a module imports, which matters only through what uses it;
- documentation: a docstring;
- none: no change in behaviour, only comments, layout, or equal values
  written differently;
- build: the commit or version a build records.

A constant whose value changes is listed with the definitions that read it.
Tables are compared row by row, each row matched by measurement, sex, and
age to 4 decimal places, as rcpchgrowth's lookups match ages, so that a row
whose age is written to other places shows as a change of age. Standard
library only.
"""

import argparse
import ast
import copy
import difflib
import hashlib
import json
import operator
import os
import re
import sys
import time
import urllib.error
import urllib.request
import warnings
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("OPENGROWTH_UPSTREAM") or Path.home() / ".cache" / "opengrowth" / "upstream")
PACKAGE = "rcpchgrowth"
PYPI = "https://pypi.org/pypi/rcpchgrowth/{}/json"
# The wheels the self-test compares, as PyPI gives their SHA-256.
PINNED = {
    "4.6.5": "9fb73405e2f7a17759809ca500f2f757bf90fbfc54b202801484e83ebd9c94ca",
    "4.6.6": "f33063014f92052655b75d6e27b2b2beef6ed093d92e4f9a39e511e54c048668",
}
# Seconds to wait before each further try at a download that failed.
RETRY_WAITS = (5, 30)
# Limits on what is read from a package.
MAX_FILES, MAX_BYTES = 5000, 200_000_000
# Modules that record a build rather than behaviour.
BUILD = {"rcpchgrowth/_build_info.py", "rcpchgrowth/_version.py"}
TABLES = "rcpchgrowth/data_tables/"
# Files derived from the others, which a change to those already shows.
DERIVED = {"dist-info/RECORD"}
ROWS_SHOWN = 20
SUMMARY_ITEMS = 6
DIFF_LINES = 400
LINE_WIDTH = 240
KINDS = ("value", "text", "code", "imports", "documentation", "none", "build", "added", "removed")


# Reading a package.


@dataclass
class Package:
    """One rcpchgrowth package, a wheel or a checkout: its files by path, the
    dist-info directory named without its version so that two packages'
    files pair up."""

    version: str
    origin: str
    files: dict
    kind: str = "wheel"


def normalise(name):
    """The path a package's file is compared under, or None to leave it out."""
    parts = name.split("/")
    if "__pycache__" in parts or name.endswith((".pyc", ".pyo")) or name.endswith("/"):
        return None
    if parts[0].endswith(".dist-info"):
        return "/".join(["dist-info", *parts[1:]])
    return name


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "opengrowth-upstream-diff"})
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or wait is None:
                sys.exit(f"{url}: {error}")
            problem = error
        except OSError as error:
            if wait is None:
                sys.exit(f"{url}: {error}")
            problem = error
        print(f"{url}: {problem}; trying again in {wait} seconds", file=sys.stderr, flush=True)
        time.sleep(wait)


def pypi_wheel(version):
    """The path of a version's wheel in the cache, downloading it if need be,
    and its SHA-256, as PINNED or PyPI gives it."""
    path = CACHE / f"{PACKAGE}-{version}.whl"
    pinned = PINNED.get(version)
    if pinned and path.exists() and sha256(path.read_bytes()) == pinned:
        return path, pinned
    release = json.loads(download(PYPI.format(version)))
    wheels = [u for u in release["urls"] if u["packagetype"] == "bdist_wheel"]
    if len(wheels) != 1:
        sys.exit(f"{PACKAGE} {version} has {len(wheels)} wheels on PyPI, where one is expected")
    digest = wheels[0]["digests"]["sha256"]
    if pinned and digest != pinned:
        sys.exit(f"PyPI gives {PACKAGE} {version}'s wheel SHA-256 {digest}, not the pinned {pinned}")
    if not (path.exists() and sha256(path.read_bytes()) == digest):
        body = download(wheels[0]["url"])
        if sha256(body) != digest:
            sys.exit(f"{wheels[0]['url']}: SHA-256 {sha256(body)}, where PyPI gives {digest}")
        CACHE.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        partial.write_bytes(body)
        partial.replace(path)
    return path, digest


def from_wheel(path, origin):
    files, total = {}, 0
    with zipfile.ZipFile(path) as wheel:
        members = wheel.infolist()
        if len(members) > MAX_FILES:
            sys.exit(f"{path}: {len(members)} files, more than {MAX_FILES}")
        for member in members:
            total += member.file_size
            if total > MAX_BYTES:
                sys.exit(f"{path}: more than {MAX_BYTES:,} bytes uncompressed")
            name = normalise(member.filename)
            if name:
                files[name] = wheel.read(member)
    found = re.search(rb"^Version: *(\S+)", files.get("dist-info/METADATA", b""), re.M)
    return Package(found.group(1).decode(errors="replace") if found else path.name, origin, files)


def from_directory(path):
    package = path if path.name == PACKAGE else path / PACKAGE
    if not (package / "__init__.py").is_file():
        sys.exit(f"{path}: holds no {PACKAGE} package")
    files = {}
    for file in sorted(package.rglob("*")):
        if len(files) >= MAX_FILES:
            sys.exit(f"{path}: more than {MAX_FILES} files")
        if file.is_file():
            name = normalise(f"{PACKAGE}/{file.relative_to(package).as_posix()}")
            if name:
                files[name] = file.read_bytes()
    project = package.parent / "pyproject.toml"
    found = re.search(r'^version\s*=\s*"([^"]+)"', project.read_text(), re.M) if project.is_file() else None
    return Package(found.group(1) if found else path.name, f"the directory `{path}`", files, "checkout")


def load(spec):
    path = Path(spec).expanduser()
    if path.is_dir():
        return from_directory(path)
    if path.is_file() and path.suffix == ".whl":
        return from_wheel(path, f"`{path.name}`, SHA-256 `{sha256(path.read_bytes())}`")
    if re.fullmatch(r"[0-9][0-9A-Za-z.+!-]*", spec):
        wheel, digest = pypi_wheel(spec)
        return from_wheel(wheel, f"its wheel from PyPI, SHA-256 `{digest}`")
    sys.exit(f"{spec}: not a version, a wheel, or a directory holding the {PACKAGE} package")


# Constants and folding.


NOT = object()
SCALARS = (int, float, complex, str, bytes, bool, type(None))
OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def value_of(node, names):
    """The value of a constant expression, given the names bound to
    constants, or NOT."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id, NOT) if isinstance(node.ctx, ast.Load) else NOT
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        operand = value_of(node.operand, names)
        if not is_number(operand):
            return NOT
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = value_of(node.left, names), value_of(node.right, names)
        if is_number(left) and is_number(right):
            if isinstance(node.op, ast.Pow) and abs(right) > 64:
                return NOT
            try:
                return OPERATORS[type(node.op)](left, right)
            except (ArithmeticError, ValueError):
                return NOT
        if isinstance(node.op, ast.Add) and isinstance(left, str) and isinstance(right, str):
            return left + right
        return NOT
    if isinstance(node, ast.JoinedStr) and all(isinstance(part, ast.Constant) for part in node.values):
        return "".join(str(part.value) for part in node.values)
    return NOT


def bound_names(statement):
    """The names a top-level statement binds, other than by assigning a
    constant. An import from rcpchgrowth.constants binds none, as the
    constants are already known. Any other binding hides a constant."""
    if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [statement.name]
    if isinstance(statement, ast.Import):
        return [(alias.asname or alias.name).split(".")[0] for alias in statement.names]
    if isinstance(statement, ast.ImportFrom):
        if statement.module and (statement.level or statement.module.startswith(PACKAGE)) and "constants" in statement.module:
            return []
        return [alias.asname or alias.name for alias in statement.names if alias.name != "*"]
    return sorted(local_names(statement))


def assignment(statement):
    """An assignment's target names and value, or ([], None)."""
    if isinstance(statement, ast.Assign) and all(isinstance(t, ast.Name) for t in statement.targets):
        return [t.id for t in statement.targets], statement.value
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.value is not None:
        return [statement.target.id], statement.value
    return [], None


def bindings(tree, outer):
    """The names bound to numbers and strings at a module's top level, in
    order, with `outer`'s for the names it does not bind itself."""
    names = dict(outer)
    for statement in tree.body:
        targets, value = assignment(statement)
        if value is not None:
            folded = value_of(value, names)
            for target in targets:
                if folded is NOT or not isinstance(folded, SCALARS):
                    names.pop(target, None)
                else:
                    names[target] = folded
            continue
        for name in bound_names(statement):
            names.pop(name, None)
    return names


def parse(source, path):
    try:
        with warnings.catch_warnings():
            # Such as an invalid escape in a string, which is upstream's to fix.
            warnings.simplefilter("ignore", SyntaxWarning)
            return ast.parse(source, filename=path)
    except SyntaxError as error:
        sys.exit(f"{path}: cannot parse: {error}")


def constants(package):
    """The names rcpchgrowth.constants binds to numbers and strings, in the
    order its __init__ imports its modules."""
    prefix = f"{PACKAGE}/constants/"
    init = package.files.get(prefix + "__init__.py", b"")
    order = [s.module for s in parse(init, prefix + "__init__.py").body if isinstance(s, ast.ImportFrom) and s.module]
    modules = [prefix + f"{m}.py" for m in order if prefix + f"{m}.py" in package.files]
    modules += sorted(p for p in package.files if p.startswith(prefix) and p.endswith(".py") and p not in modules)
    names = {}
    # Twice, so that a module may use a name from one imported after it.
    for _ in range(2):
        for path in modules:
            names = bindings(parse(package.files[path], path), names)
    return names


def local_names(node):
    """The names a definition binds inside itself, which hide the module's."""
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.arg):
            names.add(child.arg)
        elif isinstance(child, ast.Name) and not isinstance(child.ctx, ast.Load):
            names.add(child.id)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child is not node:
            names.add(child.name)
        elif isinstance(child, ast.alias):
            names.add((child.asname or child.name).split(".")[0])
        elif isinstance(child, ast.ExceptHandler) and child.name:
            names.add(child.name)
    return names


class Fold(ast.NodeTransformer):
    """Replaces each constant expression with a constant holding its value,
    and leaves out docstrings, which are compared separately."""

    def __init__(self, names):
        self.names = names

    def visit(self, node):
        if isinstance(node, ast.expr) and not isinstance(node, ast.Constant):
            value = value_of(node, self.names)
            if value is not NOT and isinstance(value, SCALARS):
                return ast.copy_location(ast.Constant(value=value), node)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and docstring(node) is not None:
            node.body = node.body[1:]
        return super().visit(node)


def docstring(node):
    body = getattr(node, "body", None)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        return body[0].value.value
    return None


def docstrings(node):
    return [d for n in ast.walk(node) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for d in [docstring(n)] if d is not None]


# Definitions and their differences.


@dataclass
class Unit:
    """A definition, or a module's imports or other top-level statements,
    with the ranges of lines that hold it."""

    key: str
    nodes: list
    ranges: list


def first_line(node):
    return min([d.lineno for d in getattr(node, "decorator_list", [])] + [node.lineno])


def lines_of(node):
    return (first_line(node), node.end_lineno)


def units(tree):
    found, seen = [], Counter()

    def add(key, nodes, ranges=None):
        seen[key] += 1
        if seen[key] > 1:
            key = f"{key} ({seen[key]})"
        found.append(Unit(key, nodes, ranges or [lines_of(n) for n in nodes]))

    imports, others = [], []
    body = tree.body
    if docstring(tree) is not None:
        add("the module's docstring", [tree.body[0]])
        body = tree.body[1:]
    for statement in body:
        targets, value = assignment(statement)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add(f"{statement.name}()", [statement])
        elif isinstance(statement, ast.ClassDef):
            members = []
            for member in statement.body:
                member_targets, member_value = assignment(member)
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add(f"{statement.name}.{member.name}()", [member])
                elif member_value is not None:
                    add(f"{statement.name}.{' = '.join(member_targets)}", [member])
                else:
                    members.append(member)
            header = ast.ClassDef(name=statement.name, bases=statement.bases, keywords=statement.keywords, body=members,
                                  decorator_list=statement.decorator_list, type_params=getattr(statement, "type_params", []))
            ast.copy_location(header, statement)
            start = first_line(statement)
            ranges = [(start, max(start, statement.body[0].lineno - 1))] + [lines_of(m) for m in members]
            add(f"class {statement.name}", [header], ranges)
        elif value is not None:
            add(f"{' = '.join(targets)} =", [statement])
        elif isinstance(statement, (ast.Import, ast.ImportFrom)):
            imports.append(statement)
        else:
            others.append(statement)
    if imports:
        add("imports", imports)
    if others:
        add("other top-level statements", others)
    return found


@dataclass
class Difference:
    kind: str
    old_line: int
    new_line: int
    scope: str
    old: object = None
    new: object = None


SKIP_FIELDS = {"ctx", "type_comment", "kind"}


def same(a, b):
    return type(a) is type(b) and repr(a) == repr(b)


def kind_of(old, new):
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return "value"
    if isinstance(old, (str, bytes)) and isinstance(new, (str, bytes)):
        return "text"
    return "code"


def constant_items(node):
    """The values of a list, tuple, or set of constants, or None."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and all(isinstance(e, ast.Constant) for e in node.elts):
        return [e.value for e in node.elts]
    return None


def differences(old, new):
    """What differs between two folded trees."""
    found = []

    def walk(a, b, scope, where):
        where = (getattr(a, "lineno", where[0]), getattr(b, "lineno", where[1]))
        if type(a) is not type(b):
            found.append(Difference("code", *where, scope))
            return
        if isinstance(a, ast.Constant):
            if not same(a.value, b.value):
                found.append(Difference(kind_of(a.value, b.value), *where, scope, a.value, b.value))
            return
        old_items, new_items = constant_items(a), constant_items(b)
        if old_items is not None and new_items is not None and len(old_items) != len(new_items):
            # Data, such as a list of ages, that gained or lost items.
            kinds = {kind_of(x, x) for x in old_items + new_items}
            found.append(Difference(kinds.pop() if len(kinds) == 1 else "code", *where, scope, old_items, new_items))
            return
        if isinstance(a, ast.AST):
            if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if a.name != b.name:
                    found.append(Difference("code", *where, scope))
                    return
                scope = a.name
            for name in a._fields:
                if name not in SKIP_FIELDS:
                    walk(getattr(a, name, None), getattr(b, name, None), scope, where)
            return
        if isinstance(a, list):
            if len(a) != len(b):
                found.append(Difference("code", *where, scope))
                return
            for x, y in zip(a, b):
                walk(x, y, scope, where)
            return
        if a != b:
            found.append(Difference("code", *where, scope))

    walk(old, new, "", (0, 0))
    return found


def segment(lines, unit):
    """A unit's source lines."""
    return [line for first, last in unit.ranges for line in lines[first - 1:last]]


@dataclass
class Change:
    """One change, in a definition, a table's row, or the package."""

    section: str
    path: str
    item: str
    kinds: tuple
    details: list = field(default_factory=list)

    def key(self):
        return (self.section, self.path, self.item, self.kinds)


def fold(nodes, names):
    hidden = set().union(*(local_names(n) for n in nodes))
    folder = Fold({k: v for k, v in names.items() if k not in hidden})
    return [folder.visit(copy.deepcopy(n)) for n in nodes]


def shown(value):
    text = repr(value)
    return text if len(text) <= 120 else text[:117] + "..."


def detail(d, own):
    """One difference, as the report gives it; `own` is the name of the
    definition it is in, which is not repeated."""
    where = f" in `{d.scope}`" if d.scope and d.scope != own else ""
    if d.kind == "code":
        return f"line {d.new_line}{where}: changed code"
    text = f"line {d.new_line}{where}: `{shown(d.old)}` to `{shown(d.new)}`"
    if is_number(d.old) and is_number(d.new):
        text += f", by {d.new - d.old:+.3g}" if d.new != d.old else f", now written as {type(d.new).__name__}"
    elif isinstance(d.old, list) and isinstance(d.new, list):
        text += f", {len(d.old)} items to {len(d.new)}"
    return text


def compare_module(path, old_source, new_source, old_names, new_names):
    """The changes to one module's definitions."""
    old_tree, new_tree = parse(old_source, path), parse(new_source, path)
    old_names, new_names = bindings(old_tree, old_names), bindings(new_tree, new_names)
    old_lines, new_lines = old_source.decode(errors="replace").splitlines(), new_source.decode(errors="replace").splitlines()
    old_units = {u.key: u for u in units(old_tree)}
    new_units = {u.key: u for u in units(new_tree)}
    changes = []
    for key in list(old_units) + [k for k in new_units if k not in old_units]:
        a, b = old_units.get(key), new_units.get(key)
        if a is None or b is None:
            kind = "imports" if key == "imports" else "added" if a is None else "removed"
            changes.append(Change("python", path, key, (kind,)))
            continue
        if segment(old_lines, a) == segment(new_lines, b):
            continue
        if path in BUILD:
            changes.append(Change("python", path, key, ("build",)))
            continue
        if key == "the module's docstring":
            changes.append(Change("python", path, key, ("documentation",)))
            continue
        found = differences(fold(a.nodes, old_names), fold(b.nodes, new_names))
        kinds = {d.kind for d in found}
        own = getattr(b.nodes[0], "name", "")
        details = [detail(d, own) for d in found]
        if [d for n in a.nodes for d in docstrings(n)] != [d for n in b.nodes for d in docstrings(n)]:
            kinds.add("documentation")
        if key == "imports" and kinds:
            kinds, details = {"imports"}, []
        changes.append(Change("python", path, key, tuple(sorted(kinds)) or ("none",), details))
    for change in changes:
        if change.item == "imports":
            old_imports = imported(old_units["imports"].nodes) if "imports" in old_units else set()
            new_imports = imported(new_units["imports"].nodes) if "imports" in new_units else set()
            change.details = [f"added `{i}`" for i in sorted(new_imports - old_imports)]
            change.details += [f"removed `{i}`" for i in sorted(old_imports - new_imports)]
    return changes


def imported(nodes):
    """What import statements import, one name at a time."""
    found = set()
    for node in nodes:
        for alias in node.names:
            name = alias.name + (f" as {alias.asname}" if alias.asname else "")
            if isinstance(node, ast.ImportFrom):
                found.add(f"from {'.' * node.level}{node.module or ''} import {name}")
            else:
                found.add(f"import {name}")
    return found


def readers(package, names):
    """For each name, the definitions in a package that read it."""
    found = {name: [] for name in names}
    for path, source in sorted(package.files.items()):
        if not path.endswith(".py"):
            continue
        for unit in units(parse(source, path)):
            used = {n.id for node in unit.nodes for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            for name in used & set(names):
                found[name].append(f"`{path.removeprefix(PACKAGE + '/')}`: `{unit.key}`")
    return found


# Tables.


def rows_of(table):
    """A table's rows, by (measurement, sex, age to 4 places, occurrence), or
    None if it is not an LMS table."""
    if not isinstance(table, dict) or not isinstance(table.get("measurement"), dict):
        return None
    rows, seen = {}, Counter()
    for measurement, by_sex in table["measurement"].items():
        if not isinstance(by_sex, dict):
            continue
        for sex, entries in by_sex.items():
            if not (isinstance(entries, list) and all(isinstance(e, dict) for e in entries)):
                return None
            for entry in entries:
                age = entry.get("decimal_age")
                key = (measurement, sex, f"{age:.4f}" if is_number(age) else repr(age))
                seen[key] += 1
                rows[(*key, seen[key])] = entry
    return rows


def texts_of(table):
    """A table's entries other than its rows."""
    out = {k: v for k, v in table.items() if k != "measurement"} if isinstance(table, dict) else {}
    measurement = table.get("measurement") if isinstance(table, dict) else None
    if isinstance(measurement, dict):
        out.update({f"measurement.{k}": v for k, v in measurement.items() if not isinstance(v, dict)})
    return out


def leaves(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, f"{path}[{i}]")
    else:
        yield path, value


def compare_table(path, old_bytes, new_bytes):
    try:
        old, new = json.loads(old_bytes), json.loads(new_bytes)
    except ValueError as error:
        return [Change("table", path, "the file", ("changed",), [f"not read as JSON: {error}"])]
    old_rows, new_rows = rows_of(old), rows_of(new)
    if old_rows is None or new_rows is None:
        a, b = dict(leaves(old)), dict(leaves(new))
        differing = [p for p in sorted(set(a) | set(b)) if not same(a.get(p, NOT), b.get(p, NOT))]
        return [Change("table", path, "values", ("values",), [f"{len(differing):,} values differ, first at {', '.join(differing[:5])}"])]
    changes = []
    old_texts, new_texts = texts_of(old), texts_of(new)
    for key in sorted(set(old_texts) | set(new_texts)):
        if not same(old_texts.get(key), new_texts.get(key)):
            changes.append(Change("table", path, key, ("text",), [f"`{shown(old_texts.get(key))}` to `{shown(new_texts.get(key))}`"]))
    for key in list(old_rows) + [k for k in new_rows if k not in old_rows]:
        a, b = old_rows.get(key), new_rows.get(key)
        item = f"{key[0]}, {key[1]}, {key[2]} years" + (f" ({key[3]})" if key[3] > 1 else "")
        if a is None or b is None:
            changes.append(Change("table", path, item, ("row added",) if a is None else ("row removed",)))
            continue
        fields = [f for f in list(a) + [f for f in b if f not in a] if not same(a.get(f), b.get(f))]
        if not fields:
            continue
        kinds = {"age" if f == "decimal_age" else "values" for f in fields}
        details = []
        for f in fields:
            x, y = a.get(f), b.get(f)
            relative = f" ({(y - x) / x:+.2%})" if is_number(x) and is_number(y) and x else ""
            details.append(f"{f} {x!r} to {y!r}{relative}")
        changes.append(Change("table", path, item, tuple(sorted(kinds)), details))
    return changes


# Package metadata.


def metadata(data):
    head = data.decode(errors="replace").split("\n\n", 1)[0]
    fields = {}
    for line in head.splitlines():
        name, _, value = line.partition(":")
        if name and value:
            fields.setdefault(name.strip(), []).append(value.strip())
    return fields


def compare_metadata(path, old_bytes, new_bytes):
    old, new = metadata(old_bytes), metadata(new_bytes)
    changes = []
    for name in sorted(set(old) | set(new)):
        a, b = old.get(name, []), new.get(name, [])
        if a == b:
            continue
        kind = {"Version": "version", "Requires-Dist": "dependencies", "Requires-Python": "dependencies"}.get(name, "text")
        details = [f"removed: `{x}`" for x in a if x not in b] + [f"added: `{x}`" for x in b if x not in a]
        changes.append(Change("package", path, name, (kind,), details))
    if old_bytes.split(b"\n\n", 1)[1:] != new_bytes.split(b"\n\n", 1)[1:]:
        changes.append(Change("package", path, "description", ("documentation",)))
    return changes


def changed_lines(old_bytes, new_bytes, most=10):
    """A small text file's removed and added lines, or nothing for any other file."""
    try:
        old, new = old_bytes.decode().splitlines(), new_bytes.decode().splitlines()
    except UnicodeDecodeError:
        return []
    removed = [f"removed: `{line}`" for line in old if line not in new]
    added = [f"added: `{line}`" for line in new if line not in old]
    return removed + added if len(removed) + len(added) <= most else [f"{len(removed)} lines removed and {len(added)} added"]


# The comparison.


@dataclass
class Comparison:
    old: Package
    new: Package
    changes: list
    diffs: dict
    readers: dict


def compare(old, new):
    old_names, new_names = constants(old), constants(new)
    changes, diffs = [], {}
    # A checkout has no wheel metadata, so compare it only between wheels.
    wheels = all(any(p.startswith("dist-info/") for p in package.files) for package in (old, new))
    for path in sorted(set(old.files) | set(new.files)):
        a, b = old.files.get(path), new.files.get(path)
        if a == b or path in DERIVED or (path.startswith("dist-info/") and not wheels):
            continue
        section = "python" if path.endswith(".py") else "table" if path.startswith(TABLES) and path.endswith(".json") else "package"
        if a is None or b is None:
            changes.append(Change(section, path, "the file", ("added",) if a is None else ("removed",)))
        elif section == "python":
            changes += compare_module(path, a, b, old_names, new_names)
        elif section == "table":
            changes += compare_table(path, a, b)
        elif path == "dist-info/METADATA":
            changes += compare_metadata(path, a, b)
        else:
            changes.append(Change(section, path, "the file", ("changed",), changed_lines(a, b)))
        if section == "python" and a is not None and b is not None:
            diffs[path] = list(difflib.unified_diff(a.decode(errors="replace").splitlines(), b.decode(errors="replace").splitlines(), f"{old.version}/{path}", f"{new.version}/{path}", lineterm=""))
    valued = [c.item.removesuffix(" =") for c in changes if c.section == "python" and "value" in c.kinds and c.item.endswith(" =")]
    return Comparison(old, new, changes, diffs, readers(new, valued))


# The report.


def plural(n, word):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def table_note(path):
    relative = path.removeprefix(TABLES)
    return f", which opengrowth embeds as `data/{relative}`" if (ROOT / "data" / relative).is_file() else ", which opengrowth does not embed"


def report(comparison):
    old, new, changes = comparison.old, comparison.new, comparison.changes
    out = [
        f"# {PACKAGE} {old.version} to {new.version}",
        "",
        f"- {old.version}: {old.origin}",
        f"- {new.version}: {new.origin}",
        "",
        "Every change between the two packages, for review under the upstream releases procedure (`qms/procedures.md`). "
        "A change of value, text, or code in Python, or a changed table row, can change what opengrowth must calculate or "
        "return, and each needs a decision: adopt it, as a clinical change if it changes a result, or record why not "
        "(`spec/standard.md` section 6). Python is compared with each name bound to a constant replaced by its value, so a "
        "change marked none differs only in comments, layout, or how an equal value is written. "
        "Generated by `s/upstream-diff`.",
        "",
        "## Summary",
        "",
    ]
    python = [c for c in changes if c.section == "python"]
    tables = [c for c in changes if c.section == "table"]
    package = [c for c in changes if c.section == "package"]
    kinds = Counter(k for c in python for k in c.kinds)
    modules = sorted({c.path for c in python})
    out.append(f"- Python: {plural(len(python), 'definition')} changed in {plural(len(modules), 'module')}"
               + (": " + ", ".join(f"{kinds[k]} {k}" for k in KINDS if kinds[k]) if python else "") + ".")
    table_kinds = Counter(k for c in tables for k in c.kinds)
    out.append(f"- Tables: {plural(len(tables), 'change')} in {plural(len({c.path for c in tables}), 'file')}"
               + (": " + ", ".join(f"{n} {k}" for k, n in sorted(table_kinds.items())) if tables else "") + ".")
    named = [f"`{c.path}`" + ("" if c.item == "the file" else f" {c.item}") for c in package]
    if len(named) > SUMMARY_ITEMS:
        named = named[:SUMMARY_ITEMS - 1] + [f"and {len(named) - SUMMARY_ITEMS + 1:,} more"]
    out.append(f"- Package: {plural(len(package), 'change')}" + (": " + ", ".join(named) if named else "") + ".")
    if python:
        out += ["", "## Python", ""]
        for path in modules:
            out += [f"### `{path}`", ""]
            for c in (c for c in python if c.path == path):
                out.append(f"- `{c.item}`: " + ", ".join(f"**{k}**" if k not in ("none", "build") else k for k in c.kinds))
                out += [f"  - {d}" for d in c.details]
                name = c.item.removesuffix(" =")
                if "value" in c.kinds and comparison.readers.get(name):
                    out.append("  - read by " + "; ".join(comparison.readers[name]))
            diff = comparison.diffs.get(path, [])
            if diff:
                shown_lines = [line if len(line) <= LINE_WIDTH else line[:LINE_WIDTH] + " ..." for line in diff[:DIFF_LINES]]
                more = [f"... {len(diff) - DIFF_LINES} more lines"] if len(diff) > DIFF_LINES else []
                out += ["", "<details><summary>Diff</summary>", "", "```diff", *shown_lines, *more, "```", "", "</details>"]
            out.append("")
    if tables:
        out += ["## Tables", ""]
        for path in sorted({c.path for c in tables}):
            found = [c for c in tables if c.path == path]
            out += [f"### `{path.removeprefix(PACKAGE + '/')}`{table_note(path)}", "",
                    "| Row or entry | Change | Detail |", "| --- | --- | --- |"]
            for c in found[:ROWS_SHOWN]:
                out.append(f"| {c.item} | {', '.join(c.kinds)} | {'; '.join(c.details)} |")
            if len(found) > ROWS_SHOWN:
                out.append(f"| ... | {len(found) - ROWS_SHOWN} more | |")
            out.append("")
    if package:
        out += ["## Package", ""]
        for c in package:
            out.append(f"- `{c.path}`, {c.item}: {', '.join(c.kinds)}" + ("; " + "; ".join(c.details) if c.details else ""))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


# The self-test.


# The 4.6.5 to 4.6.6 upgrade's changes, as (section, path, item, kinds).
# Its three clinical changes were the WHO table's girls' height row at day
# 1,827, the UK Trisomy 21 BMI limit, and exact gestational ages in the chart
# age grids; when opengrowth adopted 4.6.6, the last two came to light only
# by diffing the packages by hand.
EXPECTED = [
    ("package", "dist-info/METADATA", "Requires-Dist", ("dependencies",)),
    ("package", "dist-info/METADATA", "Version", ("version",)),
    ("package", "dist-info/WHEEL", "the file", ("changed",)),
    ("python", "rcpchgrowth/_build_info.py", "COMMIT =", ("build",)),
    # Each now names the constant for its gestation, of the same value.
    ("python", "rcpchgrowth/constants/reference_constants.py", "WHO_2006_REFERENCE_LOWER_THRESHOLD =", ("none",)),
    ("python", "rcpchgrowth/constants/reference_constants.py", "UK90_REFERENCE_LOWER_THRESHOLD =", ("none",)),
    ("python", "rcpchgrowth/constants/reference_constants.py", "UK_WHO_INFANT_LOWER_THRESHOLD =", ("none",)),
    # Clinical: exact gestational ages in the chart age grids.
    ("python", "rcpchgrowth/constants/reference_constants.py", "UK_90_PRETERM_AGES =", ("value",)),
    ("python", "rcpchgrowth/constants/reference_constants.py", "WHO_2006_UNDER_TWOS_AGES =", ("value",)),
    ("python", "rcpchgrowth/global_functions.py", "generate_centile()", ("value",)),
    ("python", "rcpchgrowth/constants/reference_constants.py", "imports", ("imports",)),
    # Clinical: the WHO girls' height row at day 1,827.
    ("table", "rcpchgrowth/data_tables/who/who_children.json", "height, female, 5.0021 years", ("values",)),
    # Clinical: the UK Trisomy 21 BMI limit, and its message.
    ("python", "rcpchgrowth/trisomy_21.py", "reference_data_absent()", ("text", "value")),
]


def self_test():
    problems = []
    comparison = compare(load("4.6.5"), load("4.6.6"))
    found = sorted(c.key() for c in comparison.changes)
    if found != sorted(EXPECTED):
        problems += [f"4.6.5 to 4.6.6: unexpected {c}" for c in found if c not in EXPECTED]
        problems += [f"4.6.5 to 4.6.6: missing {c}" for c in EXPECTED if c not in found]
    # Changes of each kind, made to 4.6.6's own module.
    path = f"{PACKAGE}/trisomy_21.py"
    package = load("4.6.6")
    source = package.files[path]
    names = constants(package)
    for description, old, new, kinds in [
        ("a comparison", b"age > 18.92", b"age >= 18.92", ("code",)),
        ("a limit", b"age > 18.92", b"age > 18.93", ("value",)),
        ("a limit written as another expression with its value", b"age > 18.92", b"age > 1892 / 100", ("none",)),
        ("a message", b"does not exist > 18.92 y.", b"does not exist above 18.92 y.", ("text",)),
        ("a comment", b"# lower threshold of trisomy_21 data", b"# term", ("none",)),
        ("a docstring", b"until 18.92y", b"to 18.92 years", ("documentation",)),
    ]:
        if source.count(old) != 1:
            problems.append(f"{path}: {old!r} is not there exactly once")
            continue
        changed = compare_module(path, source, source.replace(old, new), names, names)
        got = [(c.item, c.kinds) for c in changed]
        if got != [("reference_data_absent()", kinds)]:
            problems.append(f"{description}: {got}, where [('reference_data_absent()', {kinds})] is expected")
    # A row's age written to other places, as day 1,827's is (R62).
    table = f"{TABLES}who/who_children.json"
    doc = json.loads(package.files[table])
    moved = [r for r in doc["measurement"]["height"]["female"] if r["decimal_age"] == 5.0021]
    if len(moved) != 1:
        problems.append(f"{table}: {len(moved)} girls' height rows at 5.0021 years, where 1 is expected")
    else:
        moved[0]["decimal_age"] = 5.0020533881
        got = [(c.item, c.kinds) for c in compare_table(table, package.files[table], json.dumps(doc).encode())]
        if got != [("height, female, 5.0021 years", ("age",))]:
            problems.append(f"a row's age: {got}, where [('height, female, 5.0021 years', ('age',))] is expected")
    return comparison, problems


def main():
    parser = argparse.ArgumentParser(prog="s/upstream-diff", description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old", nargs="?", help="a version on PyPI, a wheel, or a directory holding the package")
    parser.add_argument("new", nargs="?", help="likewise")
    parser.add_argument("--self-test", action="store_true", help="check this tool against the 4.6.5 to 4.6.6 upgrade")
    args = parser.parse_args()
    if args.self_test:
        comparison, problems = self_test()
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        if problems:
            sys.exit(1)
        print(f"self-test passed: the 4.6.5 to 4.6.6 upgrade gives exactly its {len(EXPECTED)} known changes, "
              "and changes of each kind their class", file=sys.stderr)
        return
    if not (args.old and args.new):
        parser.error("give OLD and NEW, or --self-test")
    old, new = load(args.old), load(args.new)
    if old.kind != new.kind:
        sys.exit(f"{args.old} is a {old.kind} and {args.new} a {new.kind}: a wheel leaves out files that a checkout holds, "
                 "such as tests, so compare a wheel with a wheel or a checkout with a checkout. "
                 "`git archive TAG | tar -x -C DIR` makes a checkout of a release's tag.")
    sys.stdout.write(report(compare(old, new)))


if __name__ == "__main__":
    main()
