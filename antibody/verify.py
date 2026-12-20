"""Five-gate verifier gauntlet: V1 starts, V2 public tests, V3 replay, V4 feature tests, V5 held-out."""
import asyncio
import hashlib
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import AsyncIterator

from antibody import settings
from antibody.edits import EditError
from antibody.runner import ENV_ALLOWLIST, AppProcess, StartupError
from antibody.traffic import replay_samples
from antibody.types import Candidate, Deploy, GateReport, Incident
from antibody.versions import make_version

TESTS_ROOT = Path(__file__).resolve().parent.parent
PORT_BASE = settings.SHOP_PORT + 10
PORT_SPAN = 5  # the next one is for the escalation lane
GATES = ("V1", "V2", "V3", "V4", "V5")
PYTEST_TIMEOUT = 20.0  # a hang bound, not a speed target: Windows spawns slowly under load

_PROCS: dict[int, AppProcess] = {}


async def stop_app(port: int) -> None:
    proc = _PROCS.pop(port, None)
    if proc is not None:
        await proc.stop()


def _minimal_env(version: Path) -> dict:
    env = {k: os.environ[k] for k in ENV_ALLOWLIST if k in os.environ}
    env["SHOP_DIR"] = str(version)
    return env


def _tests_hash() -> str:
    h = hashlib.sha256()
    for p in sorted((TESTS_ROOT / "shop_tests").rglob("*.py")):
        h.update(str(p.relative_to(TESTS_ROOT)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()


async def _pytest(version: Path, rel_dir: str, expected_hash: str) -> tuple[bool, str]:
    basetemp = version / f".pytest-{uuid.uuid4().hex[:8]}"
    r = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
        "--basetemp", str(basetemp), str(TESTS_ROOT / rel_dir),
        cwd=str(TESTS_ROOT), env=_minimal_env(version),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(r.communicate(), timeout=PYTEST_TIMEOUT)
    except asyncio.TimeoutError:
        return False, "timeout"
    finally:
        if r.returncode is None:
            r.kill()
            await r.wait()
    text = out.decode(errors="replace")
    if _tests_hash() != expected_hash:
        return False, "tests modified during run"
    summary = next((ln for ln in reversed(text.splitlines())
                    if re.search(r"\b\d+ (passed|failed|errors?)\b", ln)), "")
    m = re.search(r"(\d+) passed", summary)
    bad = re.search(r"\b\d+ (failed|errors?)\b", summary)
    ok = r.returncode == 0 and m is not None and int(m.group(1)) >= 1 and bad is None
    return ok, (summary or text[-400:])


async def gauntlet(live_dir: Path, deploy: Deploy, incident: Incident, cand: Candidate,
                   port: int, keep_on_pass: bool = True) -> GateReport:
    t0 = time.perf_counter()
    gates = dict.fromkeys(GATES, False)
    reasons: dict[str, str] = {}
    details: dict[str, str] = {}

    def report() -> GateReport:
        return GateReport(agent=cand.agent, gates=gates, reasons=reasons,
                          passed=all(gates.values()), ms=int((time.perf_counter() - t0) * 1000),
                          details=details)

    if cand.error:
        reasons["V1"] = cand.error
        return report()
    if not cand.edits:
        reasons["V1"] = "no_edits"
        return report()
    if port in _PROCS:
        reasons["V1"] = "port_in_use"
        return report()

    try:
        version = make_version(live_dir, cand.edits, f"verify-{cand.agent}-{uuid.uuid4().hex[:6]}")
    except EditError as e:
        reasons["V1"] = e.reason
        return report()
    # Snapshot the test tree before any candidate code is started.
    tests_hash = _tests_hash()
    proc = AppProcess(version, port, version / "verify.db")
    _PROCS[port] = proc
    passed = False
    try:
        try:
            await proc.start(timeout=5.0)
        except StartupError as e:
            reasons["V1"] = "startup_failed"
            reasons["V1_log"] = e.log_tail[-500:]
            return report()
        gates["V1"] = True

        async def v3() -> tuple[bool, str]:
            fresh = await replay_samples(f"http://127.0.0.1:{port}", incident.samples)
            bad = [f"{s.journey}:{s.invariant}" for s in fresh if not s.ok]
            if not fresh:
                return False, "no replayed samples"
            if bad:
                return False, ", ".join(bad[:4])
            return True, f"{len(fresh)} samples replayed clean"

        results = await asyncio.gather(
            _pytest(version, "shop_tests/public", tests_hash),
            v3(),
            _pytest(version, f"shop_tests/features/{deploy.feature}", tests_hash),
            _pytest(version, "shop_tests/heldout", tests_hash),
        )
        for gate, (ok, why) in zip(("V2", "V3", "V4", "V5"), results):
            gates[gate] = ok
            if not ok:
                reasons[gate] = why
            elif why:
                details[gate] = why.strip()[:200]
        details["V1"] = "edits applied · app started"
        passed = all(gates.values())
        return report()
    finally:
        if not passed or not keep_on_pass:
            _PROCS.pop(port, None)
            await proc.stop()


async def first_passing(live_dir: Path, deploy: Deploy, incident: Incident,
                        candidates: AsyncIterator[Candidate], max_parallel: int = settings.GATES_AT_ONCE
                        ) -> tuple[Candidate | None, list[GateReport], int]:
    free: asyncio.Queue[int] = asyncio.Queue()
    # The last heal's winner is still serving traffic from one of these ports: skip it.
    for port in [p for p in range(PORT_BASE, PORT_BASE + PORT_SPAN) if p not in _PROCS][:max_parallel]:
        free.put_nowait(port)
    running: dict[asyncio.Task, tuple[Candidate, int]] = {}
    reports: list[GateReport] = []
    winner: Candidate | None = None
    winner_port = 0
    exhausted = False
    it = candidates.__aiter__()
    try:
        while winner is None:
            while not exhausted and len(running) < max_parallel:
                try:
                    cand = await it.__anext__()
                except StopAsyncIteration:
                    exhausted = True
                    break
                port = await free.get()
                task = asyncio.create_task(
                    gauntlet(live_dir, deploy, incident, cand, port, keep_on_pass=True))
                running[task] = (cand, port)
            if not running:
                break
            done, _ = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                cand, port = running.pop(task)
                rep = task.result()
                reports.append(rep)
                if rep.passed and winner is None:
                    winner, winner_port = cand, port
                else:
                    free.put_nowait(port)
                    if rep.passed:
                        await stop_app(port)  # a second passing candidate: never leave it running
            if winner is not None:
                for t in running:
                    t.cancel()
                await asyncio.gather(*running, return_exceptions=True)
                for _, port in running.values():
                    await stop_app(port)
                running.clear()
                break
    finally:
        if hasattr(it, "aclose"):
            await it.aclose()
    return winner, reports, winner_port
