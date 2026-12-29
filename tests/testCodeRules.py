"""Enforces the project's own rules for function names and docstrings."""

import ast
import re
from pathlib import Path

import pytest

from app.core.config import PROJECT_ROOT

CAMEL_CASE = re.compile(r"[a-z][a-zA-Z0-9]*")
PYTHON_FILES = sorted(path for folder in ("app", "migrations", "tests") for path in (PROJECT_ROOT / folder).rglob("*.py"))
SCRIPT_FILES = sorted((PROJECT_ROOT / "app/static").rglob("*.js"))


def nameFile(path: Path) -> str:
    """Shorten a path for test output.

    Args:
        path: The full path.

    Returns:
        The path inside the project.
    """
    return str(path.relative_to(PROJECT_ROOT))


def findFunctions(path: Path) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Find every function and method in a Python file.

    Args:
        path: The file.

    Returns:
        The function definitions, nested ones included.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)]


def describeGaps(function: ast.FunctionDef | ast.AsyncFunctionDef, isTest: bool) -> list[str]:
    """List what a function's docstring leaves out.

    Args:
        function: The function definition.
        isTest: Tests only need a purpose, because fixtures are their only parameters.

    Returns:
        The missing parts. Empty when the docstring is complete.
    """
    docstring = ast.get_docstring(function) or ""
    if not docstring:
        return ["docstring"]
    if isTest:
        return []
    arguments = function.args
    named = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs, arguments.vararg, arguments.kwarg]
    names = [argument.arg for argument in named if argument and argument.arg not in ("self", "cls")]
    gaps = [name for name in names if not re.search(rf"^\s*\**{name}: ", docstring, re.MULTILINE)]
    returnsNothing = function.returns is None or ast.unparse(function.returns) in ("None", "Iterator[None]")
    if not returnsNothing and "Returns:" not in docstring and "Yields:" not in docstring:
        gaps.append("Returns")
    ownNodes = [node for statement in function.body for node in walkOwnNodes(statement)]
    if any(isinstance(node, ast.Raise) for node in ownNodes) and "Raises:" not in docstring:
        gaps.append("Raises")
    return gaps


def walkOwnNodes(node: ast.AST) -> list[ast.AST]:
    """Walk a syntax tree without entering nested functions.

    Args:
        node: Where to start.

    Returns:
        The node and everything below it, except nested functions.
    """
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return []
    return [node, *(found for child in ast.iter_child_nodes(node) for found in walkOwnNodes(child))]


@pytest.mark.parametrize("path", PYTHON_FILES, ids=nameFile)
def testPythonFunctionsFollowRules(path: Path) -> None:
    """Every Python function has a camelCase name and a complete docstring."""
    problems = []
    for function in findFunctions(path):
        if not CAMEL_CASE.fullmatch(function.name):
            problems.append(f"line {function.lineno}: rename {function.name}")
        gaps = describeGaps(function, function.name.startswith("test"))
        if gaps:
            problems.append(f"line {function.lineno}: {function.name} doesn't document {', '.join(gaps)}")
    assert problems == []


@pytest.mark.parametrize("path", SCRIPT_FILES, ids=nameFile)
def testScriptFunctionsFollowRules(path: Path) -> None:
    """Every JavaScript function has a camelCase name and a documentation comment."""
    source = path.read_text(encoding="utf-8")
    names = re.findall(r"function\s*\*?\s*([^\s(]+)\s*\(", source)
    documented = re.findall(r"\*/\n(?:async )?function ([^\s(]+)\(", source)
    assert names and [name for name in names if not CAMEL_CASE.fullmatch(name)] == []
    assert names == documented


def testRulesCatchViolations() -> None:
    """The checks themselves notice bad names and missing parts."""
    source = 'def bad_name(value: int) -> int:\n    """Do it."""\n    raise ValueError\n'
    function = ast.parse(source).body[0]
    assert not CAMEL_CASE.fullmatch(function.name)
    assert describeGaps(function, False) == ["value", "Returns", "Raises"]
