"""Run a project's tests in a throwaway Docker container, so its code can't touch this machine.

Packages are installed in one container that has network access but runs no project code: only
prebuilt wheels are allowed, because building a package runs its own scripts. The tests then run
in another container with no network, no write access, no privileges, and limits on memory,
processor, processes and time.
"""
import asyncio
import re
import shutil
import uuid
from pathlib import Path

from antibody import settings
from antibody.github import CommandTimeout, WorkspaceError, run

IMAGE = settings.PYTHON_IMAGE
NODE_IMAGE = settings.NODE_IMAGE
MAX_OUTPUT = 4_000_000
LOW_DISK = 2_000_000_000
MARK = b"\n--antibody-output--\n"
# A plain package name with extras, versions and a marker: no links, paths or pip options.
SAFE_REQUIREMENT = re.compile(
    r"^[A-Za-z0-9][\w.-]*\s*(\[[\w.,\s-]*\])?\s*\(?([<>=!~]=?=?\s*[\w.*+!-]+\s*,?\s*)*\)?\s*(;[^@\n]*)?$")
LOCKED_DOWN = ["--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--pids-limit", "256", "--memory", "1g", "--memory-swap", "1g", "--cpus", "1",
               "--log-driver", "none"]
NODE_LIMITS = [{"1g": "2g", "256": "512", "1": "2"}.get(x, x) for x in LOCKED_DOWN]
TEST_SCRIPT = r"""
cp -r /src/. /work && cd /work
/env/bin/python -m pytest -q --tb=short -p no:cacheprovider --basetemp=/tmp/t \
  --junitxml=/tmp/report.xml "$@" > /tmp/output.txt 2>&1
head -c 3000000 /tmp/report.xml 2>/dev/null
printf '\n--antibody-output--\n'
tail -c 3000 /tmp/output.txt
"""
# One package broken must not stop the others, so failures are only counted.
NODE_INSTALL = r"""
bad=0
for d in /src/*/; do
  n=$(basename "$d"); mkdir -p /env/$n && cp "$d"* /env/$n/ && cd /env/$n || exit 1
  set -- --ignore-scripts --no-audit --no-fund --loglevel=error
  if [ -f package-lock.json ] && npm ci "$@"; then continue; fi
  npm install "$@" --no-package-lock --legacy-peer-deps || bad=1
done
rm -rf /env/.cache
exit $bad
"""
# Packages are linked one by one, so tools can still write their own files into node_modules.
NODE_TESTS = r"""
cp -r /src/. /work
for pair in $LINKS; do
  from=/env/${pair%%=*}/node_modules; to=/work/${pair#*=}/node_modules
  [ -d "$from" ] && mkdir -p "$to" && find "$from" -mindepth 1 -maxdepth 1 -exec ln -s -t "$to" {} +
done
cd "/work/$ROOT" || exit 1
node "$@" > /tmp/output.txt 2>&1
head -c 3000000 /tmp/report 2>/dev/null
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
    async def ready(self, image: str = IMAGE) -> None:
        try:
            code, _, _ = await run("docker", "version", "--format", "{{.Server.Version}}", timeout=10.0)
            if code == 0:
                code, _, _ = await run("docker", "image", "inspect", image, timeout=20.0)
                if code == 0:
                    return
                code, _, err = await run("docker", "pull", "-q", image, timeout=600.0)
                if code == 0:
                    return
                raise WorkspaceError(f"Could not get the {image} image: {err.strip()[-200:]}")
            problem = "Docker is not running, and projects are tested inside it"
        except CommandTimeout:
            problem = "Docker is not answering, and projects are tested inside it"
        # Docker Desktop keeps its data in the home folder's drive and stops when that is full.
        if shutil.disk_usage(Path.home()).free < LOW_DISK:
            problem += ". The drive it uses is almost full: free some space, then restart Docker"
        raise WorkspaceError(problem)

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
        python_path = ":".join("/work" if p == "." else f"/work/{p}" for p in paths)
        return await self._tests(
            IMAGE, volume, root, LOCKED_DOWN,
            {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONPATH": python_path},
            TEST_SCRIPT, [target] if target else [], timeout)

    async def install_node(self, volume: str, staged: Path, timeout: float) -> str:
        """npm install of every staged package.json, with no package's scripts. Returns the problem."""
        await self.remove(volume)
        name = f"antibody-{uuid.uuid4().hex[:12]}"
        try:
            code, _, err = await run(
                "docker", "run", "--rm", "--name", name, *NODE_LIMITS, "--tmpfs", "/tmp:size=256m",
                "-e", "HOME=/tmp", "-e", "npm_config_cache=/env/.cache",
                "-e", f"npm_config_registry={settings.NPM_REGISTRY}",
                "--mount", f"type=bind,src={staged.resolve()},dst=/src,readonly",
                "--mount", f"type=volume,src={volume},dst=/env", NODE_IMAGE,
                "sh", "-c", NODE_INSTALL, timeout=timeout)
        except WorkspaceError:
            await run("docker", "rm", "-f", name, timeout=30.0)
            raise
        return "" if code == 0 else err.strip()[-500:] or "npm could not install the packages"

    async def node_tests(self, volume: str, root: Path, package: str, links: list[str],
                         args: list[str], env: dict, timeout: float) -> tuple[bytes, str, bool]:
        """links: "0=frontend" puts the packages of staged folder 0 into frontend/."""
        return await self._tests(NODE_IMAGE, volume, root, NODE_LIMITS,
                                 {**env, "ROOT": package, "LINKS": " ".join(links)},
                                 NODE_TESTS, args, timeout)

    async def _tests(self, image: str, volume: str, root: Path, limits: list[str], env: dict,
                     script: str, args: list[str], timeout: float) -> tuple[bytes, str, bool]:
        name = f"antibody-{uuid.uuid4().hex[:12]}"
        proc = await asyncio.create_subprocess_exec(
            "docker", "run", "--rm", "--name", name, "--network", "none", *limits,
            "--user", "10001:10001",
            "--tmpfs", "/work:exec,mode=1777,size=512m", "--tmpfs", "/tmp:mode=1777,size=256m",
            "-e", "HOME=/tmp", *(x for k, v in env.items() for x in ("-e", f"{k}={v}")),
            "--mount", f"type=bind,src={root.resolve()},dst=/src,readonly",
            "--mount", f"type=volume,src={volume},dst=/env,readonly", image,
            "sh", "-c", script, "sh", *args,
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
