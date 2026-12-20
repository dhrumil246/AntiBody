"""Heal orchestrator: deploy a broken build, detect, swarm, verify, swap, log evidence."""
import asyncio
import difflib
import random
import sqlite3
import time
from pathlib import Path

from antibody import llm as llm_mod
from antibody import settings
from antibody.detect import Detector
from antibody.edits import EditError, parse_edits
from antibody.evidence import INCIDENTS_DIR, load as load_evidence, save as save_evidence
from antibody.inject import build_deploy, list_features, load_feature
from antibody.proxy import Proxy
from antibody.runner import AppProcess, StartupError
from antibody.swarm import STRATEGIES, build_prompt, run_swarm
from antibody.traffic import traffic_loop
from antibody.pr import PRBot
from antibody.types import Candidate, Deploy, GateReport, HealResult
from antibody.verify import _PROCS, first_passing, gauntlet, stop_app
from antibody.versions import make_version

PROXY_PORT = settings.SHOP_PORT
BASE_PORT = PROXY_PORT + 1
RESTOCK_BELOW = 15  # synthetic checkouts drain the shop; top it up while idle
RESTOCK_TO = 50
BROKEN_PORT = PROXY_PORT + 2
ESCALATION_PORT = PROXY_PORT + 15
DETECT_TIMEOUT = settings.DETECT_S


def recall(incidents_dir: Path, deploy, incident=None, k: int = 3) -> list[dict[str, str]]:
    """Recall prior verified fixes for the same or similar failure from saved evidence.

    Exact = same file, line and operator; similar = same file+operator or overlapping
    failing invariants. Hints only: the swarm still sees the current source and failures.
    """
    mut = deploy.mutant
    invariants = {s.invariant for s in incident.samples} if incident is not None else set()
    exact, similar = [], []
    for p in sorted(Path(incidents_dir).glob("*.json")):
        try:
            res = load_evidence(p)
        except Exception:  # noqa: BLE001 - unreadable evidence file
            continue
        w = res.winner
        if w is None or not w.edits:
            continue
        m = res.deploy.mutant
        e = w.edits[0]
        item = {
            "incident": res.incident.id,
            "feature": res.deploy.feature,
            "operator": m.operator,
            "path": m.path,
            "line": str(m.line),
            "agent": w.agent,
            "old": e.old[:400],
            "new": e.new[:400],
        }
        if m.path == mut.path and m.line == mut.line and m.operator == mut.operator:
            exact.append({**item, "kind": "exact"})
        elif m.path == mut.path and m.operator == mut.operator:
            similar.append({**item, "kind": "similar"})
        elif invariants and {s.invariant for s in res.incident.samples} & invariants:
            similar.append({**item, "kind": "similar"})
    out, seen = [], set()
    for item in exact + similar:
        key = (item["path"], item["old"], item["new"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= k:
            break
    return out


def _memory_brief(memories: list[dict[str, str]]) -> dict:
    keys = ("incident", "feature", "operator", "path", "line", "agent", "kind")
    return {"count": len(memories),
            "recalled": [{k: m[k] for k in keys if k in m} for m in memories]}


def _edits_diff(edits) -> str:
    parts = []
    for e in edits:
        parts.append("".join(difflib.unified_diff(
            e.old.splitlines(keepends=True), e.new.splitlines(keepends=True),
            fromfile=f"a/{e.path}", tofile=f"b/{e.path}")))
    return "".join(parts)


def _fresh_db(path: Path) -> None:
    """Each live app starts from the seeded catalogue, not last session's empty shelves."""
    for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm"),
              path.with_name(path.name + "-journal")):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass  # still held open (Windows): the app will reuse it


def _restock(db: Path) -> None:
    conn = sqlite3.connect(db, timeout=2.0)
    try:
        with conn:
            conn.execute("UPDATE products SET stock = ? WHERE stock < ?", (RESTOCK_TO, RESTOCK_BELOW))
    finally:
        conn.close()


class Antibody:
    def __init__(self, base: Path, model: str, n: int, llm=llm_mod,
                 incidents_dir: Path = INCIDENTS_DIR, pr_repo: str | None = None):
        self.base = Path(base)
        self.model = model
        self.n = n
        self.llm = llm
        self.incidents_dir = Path(incidents_dir)
        self.proxy = Proxy(port=PROXY_PORT, upstream_port=BASE_PORT)
        self.busy = False
        self.events: asyncio.Queue[dict] = asyncio.Queue()
        self._stop = asyncio.Event()
        self._traffic_task: asyncio.Task | None = None
        self._restock_task: asyncio.Task | None = None
        self._base_proc: AppProcess | None = None
        self._broken_proc: AppProcess | None = None
        self._broken_log = ""
        self._live_port = BASE_PORT
        self._live_proc: AppProcess | None = None
        self._incident_fut: asyncio.Future | None = None
        self._t0 = 0.0
        self.detector = Detector(window_s=1.0, min_failures=3, log_tail=self._log_tail)
        self._last_customer = 0.0
        self.pr = PRBot(pr_repo, self.base, self._emit_now) if pr_repo else None

    def _log_tail(self) -> str:
        if self._broken_proc is not None:
            tail = self._broken_proc.log_tail()
            if tail:
                return tail
        if self._broken_log:
            return self._broken_log
        return self._live_proc.log_tail() if self._live_proc else ""

    def _emit(self, stage: str, **kw) -> None:
        ev = {"stage": stage, "t_ms": int((time.time() - self._t0) * 1000) if self._t0 else 0}
        ev.update(kw)
        self.events.put_nowait(ev)

    def _emit_now(self, stage: str, **kw) -> None:
        """An event outside a break's timeline (PR progress): no t_ms offset."""
        self.events.put_nowait({"stage": stage, **kw})

    async def up(self) -> None:
        await self.proxy.start()
        base_version = make_version(self.base, [], "live-base")
        live_db = Path("runs/tmp/live.db")
        _fresh_db(live_db)
        self._base_proc = AppProcess(base_version, BASE_PORT, live_db)
        await self._base_proc.start()
        self._live_proc = self._base_proc
        self._live_port = BASE_PORT
        self._traffic_task = asyncio.create_task(
            traffic_loop(f"http://127.0.0.1:{self.proxy.port}", self._on_samples, self._stop, rps=settings.TRAFFIC_RPS))
        self._restock_task = asyncio.create_task(self._restock_loop())

    def _live_db(self) -> Path | None:
        if self._live_port == BASE_PORT and self._base_proc is not None:
            return self._base_proc.db_path
        proc = _PROCS.get(self._live_port)
        return proc.db_path if proc is not None else None

    async def _restock_loop(self) -> None:
        """Hours of synthetic orders empty the shelves, and then every cart looks broken."""
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                pass
            db = self._live_db()
            if self.busy or db is None or not db.exists():
                continue
            try:
                await asyncio.to_thread(_restock, db)
            except sqlite3.Error:
                pass  # the app owns this file; try again next round

    async def close(self) -> None:
        self._stop.set()
        if self._traffic_task is not None:
            await self._traffic_task
        if self._restock_task is not None:
            await self._restock_task
        if self._broken_proc is not None:
            await self._broken_proc.stop()
        if self._base_proc is not None:
            await self._base_proc.stop()
        await stop_app(self._live_port)
        await self.proxy.stop()
        if self.pr is not None:
            await self.pr.drain()

    def _on_customer(self, samples) -> None:
        """Throttled feed of what one customer's screen got, for the storefront view."""
        if not samples or self.events.qsize() > 100:
            return  # nobody is reading the stream: don't let it grow
        now = time.time()
        bad = next((s for s in samples if not s.ok), None)
        if now - self._last_customer < (0.15 if bad else 0.5):
            return
        self._last_customer = now
        s = bad or samples[-1]
        self.events.put_nowait({
            "stage": "customer", "ts": now, "journey": s.journey, "ok": bad is None,
            "method": s.method, "path": s.path, "status": s.status, "invariant": s.invariant,
            "detail": s.detail, "response": (s.response or "")[:900], "seed": s.seed,
            "body": s.body,
        })

    def _on_samples(self, samples) -> None:
        self._on_customer(samples)
        fut = self._incident_fut
        if fut is None or fut.done():
            return
        now = time.time()
        inc = self.detector.feed(samples, now)
        if inc is not None and not fut.done():
            fut.set_result((inc, now))

    async def break_once(self, rng: random.Random, _already_busy: bool = False,
                         deploy: Deploy | None = None) -> HealResult:
        """Ship a feature deploy carrying a bug, then heal it. A planted deploy is prebuilt."""
        if self.busy and not _already_busy:
            raise RuntimeError("busy")
        self.busy = True
        self._t0 = time.time()
        t0 = self._t0
        try:
            if deploy is None:
                feature = rng.choice(list_features(self.base / "deploys"))
                deploy = await build_deploy(self.base, feature, rng)
            title = load_feature(deploy.feature, self.base / "deploys")[0]
            memories = recall(self.incidents_dir, deploy)
            # Every deploy is built from base: the previous heal is replaced, never stacked.
            # ponytail: one live app at a time; concurrent tenants would need per-customer versions.
            if self._broken_proc is not None:
                await self._broken_proc.stop()
                self._broken_proc = None
            self._broken_log = ""
            broken_db = Path("runs/tmp/broken.db")
            _fresh_db(broken_db)
            broken = AppProcess(deploy.version_dir, BROKEN_PORT, broken_db)
            try:
                await broken.start()
                self._broken_proc = broken
            except StartupError as e:
                self._broken_log = e.log_tail
            self.proxy.set_upstream(BROKEN_PORT)
            t_swap = time.time()
            inject_ms = int((t_swap - t0) * 1000)
            source = {f"shop/{p.name}": p.read_text(encoding="utf-8")
                      for p in sorted((deploy.version_dir / "shop").glob("*.py"))}
            m = deploy.mutant
            self._emit("injected", feature=deploy.feature, feature_title=title,
                       deploy_id=deploy.id, ms=inject_ms, n=self.n,
                       memory=_memory_brief(memories),
                       mutant={"path": m.path, "line": m.line, "operator": m.operator,
                               "before": m.edit.old, "after": m.edit.new, "planted": m.planted},
                       sources={k: v for k, v in source.items() if v.strip()})
            if self.pr is not None:
                self.pr.on_deploy(deploy, title)

            self.detector.reset()
            self.detector.deploy_id = deploy.id
            self._incident_fut = asyncio.get_running_loop().create_future()
            try:
                incident, t_detect = await asyncio.wait_for(self._incident_fut, timeout=DETECT_TIMEOUT)
            except asyncio.TimeoutError:
                self.proxy.set_upstream(self._live_port)
                if self._broken_proc is not None:
                    await self._broken_proc.stop()
                    self._broken_proc = None
                self.detector.reset()
                self.detector.deploy_id = ""
                self._incident_fut = None
                raise TimeoutError(
                    f"live traffic never failed often enough to fire the detector in "
                    f"{DETECT_TIMEOUT:.0f} s, so traffic went back to the last good app") from None
            detect_ms = int((t_detect - t0) * 1000)
            self._emit("detected", incident=incident.id, ms=detect_ms,
                       samples=[{"journey": s.journey, "method": s.method, "path": s.path,
                                 "status": s.status, "invariant": s.invariant,
                                 "detail": s.detail, "response": (s.response or "")[:300]}
                                for s in incident.samples[:8]])

            memories = recall(self.incidents_dir, deploy, incident)
            candidates: list[Candidate] = []
            reports: list[GateReport] = []
            times = {"first": None, "last": None}

            async def wrapped():
                async for c in run_swarm(incident, source, self.model, self.n, llm=self.llm,
                                         memories=memories):
                    now = time.time()
                    times["last"] = now
                    if c.error is None and c.edits and times["first"] is None:
                        times["first"] = now
                    tok_s = round(c.tokens / max(c.finished - c.started, 1e-3), 1)
                    self._emit("candidate", agent=c.agent, tokens=c.tokens, tok_s=tok_s,
                               edits=len(c.edits), error=c.error,
                               diff=_edits_diff(c.edits) if c.error is None else "",
                               edit_list=[{"path": e.path, "old": e.old[:2000], "new": e.new[:2000]}
                                          for e in c.edits] if c.error is None else [],
                               ms=int((now - t0) * 1000))
                    candidates.append(c)
                    yield c

            winner, reports, winner_port = await first_passing(
                deploy.version_dir, deploy, incident, wrapped())
            for rep in reports:
                self._emit("gates", agent=rep.agent, gates=rep.gates, passed=rep.passed,
                           reasons={k: str(v)[:240] for k, v in rep.reasons.items()},
                           details=rep.details,
                           ms=int((time.time() - t0) * 1000))
            t_verified = time.time()
            escalated = False

            if winner is None:
                model = llm_mod.backup_model()
                if model:
                    escalated = True
                    system, user = build_prompt(incident, source, STRATEGIES[0], memories)
                    started = time.time()
                    try:
                        text, tokens, _ = await self.llm.complete(
                            model, system, user, backup=True, timeout=60.0)
                        esc = Candidate(agent="escalation", model=model, edits=parse_edits(text),
                                        started=started, finished=time.time(), tokens=tokens,
                                        error=None)
                    except Exception as e:  # noqa: BLE001
                        reason = e.reason if isinstance(e, EditError) else f"{type(e).__name__}: {str(e)[:200]}"
                        esc = Candidate(agent="escalation", model=model, edits=[], started=started,
                                        finished=time.time(), tokens=0, error=reason)
                    candidates.append(esc)
                    rep = await gauntlet(deploy.version_dir, deploy, incident, esc,
                                         ESCALATION_PORT, keep_on_pass=True)
                    reports.append(rep)
                    if rep.passed:
                        winner, winner_port = esc, ESCALATION_PORT
                    t_verified = time.time()

            first_t = times["first"] or times["last"] or t_verified
            timings = {
                "inject": inject_ms,
                "detect": detect_ms,
                "first_candidate": int((first_t - t0) * 1000),
                "verified": int((t_verified - t0) * 1000),
                "swapped": 0,
            }

            if winner is not None:
                self.proxy.set_upstream(winner_port)
                t_swapped = time.time()
                self._emit("verified", agent=winner.agent, ms=int((t_verified - t0) * 1000))
                self._emit("swapped", port=winner_port, ms=int((t_swapped - t0) * 1000),
                           incident=incident.id, feature=deploy.feature, feature_title=title,
                           winner=winner.agent, timings=timings)
                if self._broken_proc is not None:
                    await self._broken_proc.stop()
                    self._broken_proc = None
                old_port = self._live_port
                if old_port == BASE_PORT:
                    if self._base_proc is not None:
                        await self._base_proc.stop()
                        self._base_proc = None
                else:
                    await stop_app(old_port)
                self._live_port = winner_port
                self._live_proc = None
            else:
                self.proxy.set_upstream(self._live_port)
                t_swapped = time.time()
                if self._broken_proc is not None:
                    await self._broken_proc.stop()
                    self._broken_proc = None
                self._emit("unhealed", ms=int((t_swapped - t0) * 1000), incident=incident.id,
                           feature=deploy.feature, feature_title=title, timings=dict(timings))

            timings["swapped"] = int((t_swapped - t0) * 1000)
            total, failed = self.proxy.since(t_swap)
            self.detector.reset()
            self.detector.deploy_id = ""
            self._incident_fut = None
            result = HealResult(
                incident=incident, deploy=deploy, winner=winner, candidates=candidates,
                reports=reports, timings=timings, failed_requests=failed,
                total_requests=total, escalated=escalated, memory=memories,
            )
            save_evidence(result, self.incidents_dir)
            if self.pr is not None:
                self.pr.after_heal(result, title)
            return result
        finally:
            self.busy = False
