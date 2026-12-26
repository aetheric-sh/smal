"""Compare every reachable transition with two independently compiled C programs."""

import os
import subprocess
import sys
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from smal.codegen.c import CBackend, CTypeError
from smal.core.exploration import (
    DEFAULT_CONFIGURATIONS,
    DEFAULT_DISPATCHES,
    CheckResult,
    Status,
    check,
)
from smal.core.ir import MachineIR
from smal.verification.harness import Harness, render_probe

STRICT = ("-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion", "-Wsign-compare", "-pedantic")
SANITIZERS = (
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
    "-fno-omit-frame-pointer",
)


@dataclass(frozen=True, slots=True)
class Verification:
    """Pipeline outcome, reference coverage and shortest behavioral counterexample."""

    status: Status
    reference: CheckResult
    reason: str = ""
    trace: tuple[str, ...] | None = None


def _remaining(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _run(
    command: list[str | Path], deadline: float | None, data: str = ""
) -> subprocess.CompletedProcess[str]:
    # Leak scanning requires ptrace access on Linux. The generated API is allocation-free.
    env = os.environ.copy()
    env.setdefault("ASAN_OPTIONS", "detect_leaks=0")
    return subprocess.run(
        command,
        env=env,
        input=data,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=_remaining(deadline),
        check=False,
    )


def _compare(
    reference: CheckResult,
    harness: Harness,
    programs: dict[str, Path],
    deadline: float | None,
) -> Verification:
    # The initial pair and all matching successors lie on the diagonal of the
    # product. Thus reference BFS order covers every reachable pair until divergence.
    if reference.range_error:
        # Check the failing dispatch for the right error and complete rollback.
        vectors = iter([harness.vector(*reference.range_error)])
    else:
        vectors = (
            harness.vector(state, event)
            for state in reference.predecessors
            for event in harness.machine.events
        )
    while batch := list(islice(vectors, 4096)):
        data = "".join(v.request for v in batch)
        for label, program in programs.items():
            run = _run([program], deadline, data)
            lines = run.stdout.splitlines()
            if not lines or lines[0] != harness.initial:
                actual = lines[0] if lines else "no output"
                reason = f"{label} initialization: expected {harness.initial}, got {actual}"
                return Verification(
                    Status.FAIL, reference, (reason + "\n" + run.stderr).strip(), ()
                )
            for i, vector in enumerate(batch, 1):
                actual = lines[i] if i < len(lines) else "no output"
                if actual != vector.expected:
                    trace = (*reference.trace_to(vector.before), vector.event)
                    reason = (
                        f"{label} after {vector.event}: expected {vector.expected}, got {actual}"
                    )
                    return Verification(
                        Status.FAIL, reference, (reason + "\n" + run.stderr).strip(), trace
                    )
            if run.returncode or run.stderr or len(lines) != len(batch) + 1:
                return Verification(
                    Status.FAIL,
                    reference,
                    f"{label} unexpected probe output or exit {run.returncode}: {run.stderr}",
                )
    _remaining(deadline)
    return Verification(reference.status, reference, reference.reason, reference.trace)


def _build_and_compare(
    machine: MachineIR,
    reference: CheckResult,
    directory: Path,
    deadline: float | None,
    backend: CBackend,
) -> Verification:
    files = backend.generate(machine)
    if files != backend.generate(machine):
        return Verification(Status.FAIL, reference, "C generation is not deterministic")
    for file in files:
        (directory / file.path).write_bytes(file.content.encode("utf-8"))
    probe = render_probe(machine, directory, backend.options)
    source = directory / files[1].path
    programs = {}
    # Avoid PIE/ASan shadow address collisions on Linux with high ASLR entropy.
    sanitizers = SANITIZERS + (("-no-pie",) if sys.platform.startswith("linux") else ())
    for label, flags in (("C11", ()), ("ASan/UBSan", sanitizers)):
        program = directory / ("sanitized" if flags else "strict")
        build = _run(
            [os.getenv("CC", "cc"), *STRICT, *flags, source, probe, "-o", program], deadline
        )
        if build.returncode:
            status = Status.INCONCLUSIVE if flags else Status.FAIL
            return Verification(status, reference, f"{label} compilation failed: {build.stderr}")
        programs[label] = program
    return _compare(reference, Harness(machine), programs, deadline)


def verify(
    machine: MachineIR,
    *,
    max_configurations: int = DEFAULT_CONFIGURATIONS,
    max_dispatches: int = DEFAULT_DISPATCHES,
    timeout: float | None = None,
    backend: CBackend | None = None,
) -> Verification:
    """Check properties and compare generated C under a shared wall-clock budget."""
    deadline = None if timeout is None else monotonic() + timeout
    reference = check(
        machine,
        max_configurations=max_configurations,
        max_dispatches=max_dispatches,
        timeout=timeout,
    )
    if reference.status is not Status.PASS and not reference.range_error:
        return Verification(reference.status, reference, reference.reason, reference.trace)
    try:
        with TemporaryDirectory(prefix="smal-verify-") as directory:
            result = _build_and_compare(
                machine, reference, Path(directory), deadline, backend or CBackend()
            )
    except CTypeError as error:
        result = Verification(Status.FAIL, reference, str(error.diagnostic))
    except (TimeoutError, subprocess.TimeoutExpired):
        result = Verification(Status.INCONCLUSIVE, reference, "Time limit reached")
    except MemoryError:
        result = Verification(Status.INCONCLUSIVE, reference, "Memory exhausted")
    except OSError as error:
        result = Verification(Status.INCONCLUSIVE, reference, str(error))
    if reference.range_error and result.trace is None:
        # Tool failures cannot erase an already proven reference violation.
        reason = f"{reference.reason}\n{result.reason}"
        return Verification(Status.FAIL, reference, reason, reference.trace)
    return result
