"""Run the test suite as several groups of files, each in its own process, a few of them at a time.

One process for the whole suite outgrows the memory of a CI machine, and a crash in it hides the
result of every test after it. Options after `--` go to pytest:

    python scripts/run_test_groups.py tests --ignore tests/fuzzing --groups 8 --at-once 2 -- -q
"""
import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, NamedTuple, Sequence

# The long format prints the arguments of a failed test: with a widget that PySide has broken, that crashes pytest
# and hides the failure (PYSIDE-3524).
PYTEST = [sys.executable, "-m", "pytest", "--tb=short"]
_NO_TESTS_COLLECTED = 5
_COUNTS = re.compile(r"\d+ \w+.* in [\d.]+s")


class Result(NamedTuple):
    number: int
    files: List[Path]
    code: int
    seconds: float
    output: str


def test_files(paths: Sequence[Path], ignored: Sequence[Path]) -> List[Path]:
    found = {file for path in paths for file in ([path] if path.is_file() else path.rglob("test_*.py"))}
    return sorted(file for file in found if not any(file.is_relative_to(folder) for folder in ignored))


def split(files: List[Path], count: int) -> List[List[Path]]:
    """Neighbours stay together. The size of a file stands for the time it takes: nothing to keep up to date."""
    count = min(count, len(files))
    total = sum(file.stat().st_size for file in files)
    groups: List[List[Path]] = [[]]
    before = 0
    for index, file in enumerate(files):
        missing = count - len(groups)
        full = before >= total * len(groups) / count or len(files) - index == missing
        if groups[-1] and missing and full:
            groups.append([])
        groups[-1].append(file)
        before += file.stat().st_size
    return groups


def run(number: int, files: List[Path], options: Sequence[str]) -> Result:
    start = time.monotonic()
    environment = {**os.environ, "COVERAGE_FILE": f".coverage.{number}"}
    with tempfile.TemporaryFile() as output:
        code = subprocess.run([*PYTEST, *options, *map(str, files)], env=environment,
                              stdout=output, stderr=subprocess.STDOUT).returncode
        output.seek(0)
        text = output.read().decode(errors="replace")
    return Result(number, files, 0 if code == _NO_TESTS_COLLECTED else code, time.monotonic() - start, text)


def outcome(code: int) -> str:
    if code == 0:
        return "passed"
    return f"CRASHED ({signal.Signals(-code).name})" if code < 0 else f"FAILED (exit code {code})"


def summary(result: Result) -> str:
    counts = f"between {result.files[0]} and {result.files[-1]}"
    if result.code >= 0:
        counts = next((line.strip("= ") for line in reversed(result.output.splitlines()) if _COUNTS.search(line)), "")
    return f"group {result.number}: {outcome(result.code)} in {result.seconds:.0f} s, {len(result.files)} files, {counts}"


def failures(result: Result) -> List[str]:
    return [line for line in result.output.splitlines() if line.startswith(("FAILED ", "ERROR ")) and "::" in line]


def join_coverage(report: str) -> None:
    # --ignore-errors as pytest-cov does: PySide has modules without a source file
    for step in (["combine", "-q"], ["xml", "-q", "--ignore-errors", "-o", report]):
        subprocess.run([sys.executable, "-m", "coverage", *step], check=True,
                       env={**os.environ, "COVERAGE_FILE": ".coverage"})


def show(result: Result) -> None:
    print(f"::group::{summary(result)}\n{result.output}\n::endgroup::", flush=True)


def parse(argv: Sequence[str]):
    own, options = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--ignore", action="append", default=[], type=Path)
    parser.add_argument("--groups", type=int, default=8)
    parser.add_argument("--at-once", type=int, default=1)
    parser.add_argument("--coverage-xml", help="measure coverage, and write the report of all the groups there")
    return parser.parse_args(own), list(options)


def main(argv: Sequence[str]) -> int:
    arguments, options = parse(argv)
    if arguments.coverage_xml:
        options = ["--cov=.", "--cov-report=", *options]
    groups = split(test_files(arguments.paths, arguments.ignore), arguments.groups)
    results = []
    with ThreadPoolExecutor(arguments.at_once) as pool:
        for running in [pool.submit(run, number, files, options) for number, files in enumerate(groups, 1)]:
            results.append(running.result())
            show(results[-1])
    for result in results:
        print(summary(result), *failures(result), sep="\n    ")
    if arguments.coverage_xml:
        join_coverage(arguments.coverage_xml)
    failed = sum(result.code != 0 for result in results)
    print(f"{failed} of {len(results)} groups failed" if failed else f"{len(results)} groups passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
