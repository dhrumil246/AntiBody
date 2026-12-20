"""Postmortem markdown for one incident, built only from its evidence (no model call)."""
import difflib

from antibody import settings
from antibody.types import Edit, HealResult

LINK = f"[Antibody]({settings.SOURCE_URL})" if settings.SOURCE_URL else "Antibody"

ROOT_CAUSE = {
    "flip_compare": "a comparison operator was flipped",
    "swap_arith": "an arithmetic operator was swapped",
    "off_by_one": "a numeric constant is off by one",
    "delete_stmt": "a statement was deleted",
    "drop_none_check": "a None check was inverted",
    "return_none": "a function returns None instead of its value",
    "status_code": "an HTTP status code was changed",
    "sql_clause": "a SQL WHERE clause was dropped",
    "custom": "a hand-written edit changed the behaviour",
}

GATES = [
    ("V1", "edits apply and the patched app starts"),
    ("V2", "public test suite"),
    ("V3", "captured failing journeys replayed with the same seeds"),
    ("V4", "the deployed feature's own tests (a rollback fails here)"),
    ("V5", "held-out tests the agents never saw"),
]


def _ms(v) -> str:
    if v is None:
        return "n/a"
    return f"{v} ms" if v < 1000 else f"{v / 1000:.2f} s"


def _diff(edits: list[Edit]) -> str:
    parts = []
    for e in edits:
        parts.append("".join(difflib.unified_diff(
            e.old.splitlines(keepends=True), e.new.splitlines(keepends=True),
            fromfile=f"a/{e.path}", tofile=f"b/{e.path}")))
    return "".join(parts).rstrip("\n")


def _cell(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    text = text if len(text) <= limit else text[:limit - 1] + "…"
    return text.replace("|", "\\|")


def title_line(result: HealResult, feature_title: str) -> str:
    m = result.deploy.mutant
    t = result.timings
    if result.winner is not None:
        return (f"Antibody fix: {feature_title} — {ROOT_CAUSE.get(m.operator, m.operator)} "
                f"({m.path}:{m.line}), healed in {_ms(t.get('swapped', 0) - t.get('detect', 0))}")
    return f"Antibody could not heal {feature_title} ({m.path}:{m.line}) — rolled back"


def render(result: HealResult, feature_title: str) -> str:
    inc, dep, m, t = result.incident, result.deploy, result.deploy.mutant, result.timings
    healed = result.winner is not None
    d2s = t.get("swapped", 0) - t.get("detect", 0)
    cause = ROOT_CAUSE.get(m.operator, m.operator)
    who = "planted by a viewer" if getattr(m, "planted", False) else "injected at random"
    out = [f"# Postmortem: {feature_title} — {'healed' if healed else 'rolled back'}", ""]

    if healed:
        out.append(
            f"A deploy of **{feature_title}** shipped a bug: {cause} in `{m.path}` near line "
            f"{m.line}. Live traffic caught it {_ms(t.get('detect', 0) - t.get('inject', 0))} after "
            f"the deploy went live. {result.winner.agent} wrote the fix, it passed every gate, "
            f"and traffic switched to the patched app **{_ms(d2s)} after detection**, with no "
            f"rollback: the feature stayed live.")
    else:
        out.append(
            f"A deploy of **{feature_title}** shipped a bug: {cause} in `{m.path}` near line "
            f"{m.line}. Live traffic caught it, but no candidate passed every gate, so the proxy "
            f"rolled back to the previous version ({feature_title} removed) {_ms(d2s)} after "
            "detection. A human needs to look at this one.")
    out += ["", f"_Incident `{inc.id}` · deploy `{dep.id}` · bug {who}._", ""]

    out += ["## Timeline", "", "| step | time from deploy |", "|---|---|"]
    for key, label in (("inject", "bug goes live"), ("detect", "detector fires"),
                       ("first_candidate", "first candidate patch"), ("verified", "verified"),
                       ("swapped", "traffic switched" if healed else "rolled back")):
        out.append(f"| {label} | {_ms(t.get(key))} |")
    out += ["", f"{result.failed_requests} of {result.total_requests} requests returned a server error "
                "between the deploy and the switch. A wrong answer still returns 200: those are "
                "the checks below.", ""]

    out += ["## What users saw", ""]
    for s in inc.samples[:6]:
        out.append(f"- `{s.method} {s.path}` → HTTP {s.status}: **{s.invariant}** broke "
                   f"({_cell(s.detail, 120)})")
    out.append("")

    out += ["## Root cause", "", f"The deploy changed this ({cause}):", "", "```diff",
            _diff([m.edit]), "```", ""]

    if healed:
        out += ["## The fix", "",
                f"Written by **{result.winner.agent}** (`{result.winner.model}`) from the failing "
                "requests, the log tail and the current source only: no tests, no diff, no deploy "
                "history.", "", "```diff", _diff(result.winner.edits), "```", ""]

    win_rep = next((r for r in result.reports
                    if result.winner and r.agent == result.winner.agent and r.passed), None)
    if win_rep:
        out += ["## Verification", "", "| gate | check | result |", "|---|---|---|"]
        for g, label in GATES:
            out.append(f"| {g} | {label} | {'pass' if win_rep.gates.get(g) else 'fail'} |")
        out.append("")

    out += ["## The swarm", "", "| agent | outcome | detail |", "|---|---|---|"]
    reports = {r.agent: r for r in result.reports}
    for c in result.candidates:
        r = reports.get(c.agent)
        if result.winner is not None and c.agent == result.winner.agent:
            outcome, detail = "winner", "passed V1–V5"
        elif c.error:
            outcome, detail = "no patch", c.error
        elif r is None:
            outcome, detail = "not verified", "a winner was found first"
        elif r.passed:
            outcome, detail = "passed", "also passed; a faster candidate won"
        else:
            failed = next((g for g, _ in GATES if not r.gates.get(g)), "V1")
            outcome, detail = f"failed {failed}", r.reasons.get(failed, "")
        out.append(f"| {c.agent} | {outcome} | {_cell(detail)} |")
    out.append("")
    if result.escalated:
        model = next((c.model for c in result.candidates if c.agent == "escalation"), "auto")
        name = "Nexus Auto" if model == "auto" else f"the backup model `{model}`"  # auto: old runs
        out += [f"The swarm found no fix, so the incident was escalated to {name}.", ""]

    out += ["---", "", f"Generated by {LINK} from saved "
            f"evidence (`runs/incidents/{inc.id}.json`). Replay it offline with "
            f"`python -m antibody replay runs/incidents/{inc.id}.json`."]
    return "\n".join(out) + "\n"
