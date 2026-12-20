"""Run a project's tests in a throwaway Docker container, so its code can't touch this machine.

Packages are installed in one container that has network access but runs no project code: only
prebuilt wheels are allowed, because building a package runs its own scripts. The tests then run
in another container with no network, no write access, no privileges, and limits on memory,
processor, processes and time.
"""
import asyncio
import re
import uuid
from pathlib import Path

from antibody.github import WorkspaceError, run

IMAGE = "python:3.12-slim"
MAX_OUTPUT = 4_000_000
MARK = b"\n--antibody-output--\n"
# A plain package name with extras, versions and a marker: no links, paths or pip options.
SAFE_REQUIREMENT = re.compile(
    r"^[A-Za-z0-9][\w.-]*\s*(\[[\w.,\s-]*\])?\s*\(?([<>=!~]=?=?\s*[\w.*+!-]+\s*,?\s*)*\)?\s*(;[^@\n]*)?$")
LOCKED_DOWN = ["--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--pids-limit", "256", "--memory", "1g", "--memory-swap", "1g", "--cpus", "1",
               "--log-driver", "none"]
TEST_SCRIPT = r"""
cp -r /src/. /work && cd /work
/env/bin/python -m pytest -q --tb=short -p no:cacheprovider --basetemp=/tmp/t \
  --junitxml=/tmp/report.xml "$@" > /tmp/output.txt 2>&1
head -c 3000000 /tmp/report.xml 2>/dev/null
printf '\n--antibody-output--\n'
tail -c 3000 /tmp/output.txt
"""


def safe_requirements(lines: list[str]) -> tuple[list[str], list[str]]:
    """Split requirement lines into (plain packages, everything we refuse to install)."""
    safe, refused = [], []
    for line in lines:
        line = re.sub(r"(^|\s)#.*$", "", line).strip()
        if line:
            (safe if SAFE_REQUIREMENT.match(line) else refused).append(line)
    return safe, refused


class Sandbox:
    async def ready(self) -> None:
        code, _, _ = await run("docker", "version", "--format", "{{.Server.Version}}", timeout=30.0)
        if code != 0:
            raise WorkspaceError("Projects run inside Docker here, and Docker is not running")
        code, _, _ = await run("docker", "image", "inspect", IMAGE, timeout=30.0)
        if code != 0:
            code, _, err = await run("docker", "pull", "-q", IMAGE, timeout=600.0)
            if code != 0:
                raise WorkspaceError(f"Could not get the Python image: {err.strip()[-200:]}")

    async def install(self, volume: str, packages: list[str], timeout: float) -> str:
        """Fill the volume with a fresh environment. Returns the problem, or ""."""
        await self.remove(volume)
        name = f"antibody-{uuid.uuid4().hex[:12]}"
        script = ('python -m venv /env && /env/bin/pip install -q --disable-pip-version-check '
                  '--no-input --only-binary=:all: "$@"')
        problem = ""
        try:
            for wanted in (["pytest"], packages):
                if not wanted:
                    continue
                code, _, err = await run(
                    "docker", "run", "--rm", "--name", name, *LOCKED_DOWN,
                    "--tmpfs", "/tmp:size=1g", "-e", "HOME=/tmp",
                    "--mount", f"type=volume,src={volume},dst=/env", IMAGE,
                    "sh", "-c", script, "sh", "--", *wanted, timeout=timeout)
                if code != 0:
                    problem = err.strip()[-500:] or "the packages could not be installed"
                    if wanted == ["pytest"]:
                        raise WorkspaceError(f"Could not prepare Python for this project: {problem}")
        except WorkspaceError:
            await run("docker", "rm", "-f", name, timeout=30.0)
            raise
        return problem

    async def has(self, volume: str) -> bool:
        return (await run("docker", "volume", "inspect", volume, timeout=30.0))[0] == 0

    async def remove(self, volume: str) -> None:
        await run("docker", "volume", "rm", "-f", volume, timeout=60.0)

    async def pytest(self, volume: str, root: Path, paths: list[str], target: str | None,
                     timeout: float) -> tuple[bytes, str, bool]:
        """(junit report, output, timed out)"""
        name = f"antibody-{uuid.uuid4().hex[:12]}"
        python_path = ":".join("/work" if p == "." else f"/work/{p}" for p in paths)
        proc = await asyncio.create_subprocess_exec(
            "docker", "run", "--rm", "--name", name, "--network", "none", *LOCKED_DOWN,
            "--user", "10001:10001",
            "--tmpfs", "/work:exec,mode=1777,size=512m", "--tmpfs", "/tmp:mode=1777,size=256m",
            "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONIOENCODING=utf-8",
            "-e", f"PYTHONPATH={python_path}",
            "--mount", f"type=bind,src={root.resolve()},dst=/src,readonly",
            "--mount", f"type=volume,src={volume},dst=/env,readonly", IMAGE,
            "sh", "-c", TEST_SCRIPT, "sh", *([target] if target else []),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        data, timed_out = b"", False

        async def read() -> bytes:
            out = b""
            # A project could print without end, so stop listening at a limit.
            while len(out) < MAX_OUTPUT and (chunk := await proc.stdout.read(65536)):
                out += chunk
            return out

        try:
            data = await asyncio.wait_for(read(), timeout=timeout)
        except asyncio.TimeoutError:
            timed_out = True
        finally:
            # Stopping the docker command does not stop its container.
            await run("docker", "rm", "-f", name, timeout=60.0)
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            await proc.wait()
        report, _, output = data.rpartition(MARK)
        return report.strip(), output.decode("utf-8", "replace"), timed_out
