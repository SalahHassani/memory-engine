"""Offline repository policy checks. Run from the repository root."""

import ast
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

CLIENT = "backend/app/ai/client.py"
WORKFLOW = ".github/workflows/ci.yml"
# Check the expected lines of this workflow, not arbitrary YAML semantics.
CI_LINES = (
    "contents: read",
    "run: uv run pytest --cov=app --cov-report=term",
    "run: uv run pip-audit --progress-spinner off",
    "run: npm audit --audit-level=high",
    "fetch-depth: 0",
    "run: gitleaks git . --no-banner --redact --exit-code 1",
    "run: make security",
)


def restricted(name):
    path = PurePosixPath(name.lower())
    return (
        path.name.startswith(".env")
        or path.name in {"keyfile.json", "uv.lock"}
        or path.name.endswith(
            (
                ".db",
                ".sqlite",
                ".sqlite3",
                ".mebackup",
                ".bundle",
                ".pem",
                ".key",
                ".gguf",
                ".safetensors",
            )
        )
        or bool({"vault", "inbox", "exports", "models"} & set(path.parts[:-1]))
        or (path.parts[0] == "data" and str(path) != "data/readme.md")
    )


def imports_sdk(source):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(
            alias.name.split(".")[0] == "anthropic" for alias in node.names
        ):
            return True
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[0] == "anthropic"
        ):
            return True
    return False


def check():
    raw = subprocess.check_output(["git", "ls-files", "-z", "--cached"])
    names = set(os.fsdecode(raw).split("\0")) - {""}
    errors = []
    count = 0
    if WORKFLOW not in names:
        errors.append("Missing tracked CI workflow")
    for name in sorted(names):
        if restricted(name):
            errors.append(f"Restricted tracked path: {name!a}")
            continue
        if name != WORKFLOW and not (
            name.startswith("backend/app/") and name.endswith(".py")
        ):
            continue
        path = Path(name)
        if (
            path.is_symlink()
            or any(parent.is_symlink() for parent in path.parents)
            or not path.is_file()
        ):
            errors.append(f"Expected regular file: {name!a}")
            continue
        try:
            source = path.read_text(encoding="utf-8")
            if name == WORKFLOW:
                lines = {
                    line.strip().removeprefix("- ") for line in source.splitlines()
                }
                errors.extend(
                    f"Missing CI line: {line}" for line in CI_LINES if line not in lines
                )
            else:
                count += 1
                if imports_sdk(source) and name != CLIENT:
                    errors.append(
                        f"Direct Anthropic SDK import outside {CLIENT}: {name!a}"
                    )
        except (OSError, UnicodeError, SyntaxError, ValueError):
            errors.append(f"Could not read or parse: {name!a}")
    if not count:
        errors.append("No backend Python sources checked")
    print(
        f"Checked {len(names)} tracked paths, {count} backend Python files and CI workflow markers."
    )
    return errors


if __name__ == "__main__":
    findings = check()
    for finding in findings:
        print(finding, file=sys.stderr)
    sys.exit(bool(findings))
