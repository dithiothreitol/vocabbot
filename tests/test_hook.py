"""The confirmation gate: a commit and a direct write go to the host's permission prompt."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from conftest import make_learner, moment

from vocabbot import plans
from vocabbot.courses import Catalog

REPO = Path(__file__).resolve().parents[1]
HOOKS = REPO / "plugin" / "hooks"
_spec = importlib.util.spec_from_file_location("vocabbot_gate_hook", HOOKS / "gate.py")
assert _spec is not None and _spec.loader is not None
gate_hook = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gate_hook
sys.dont_write_bytecode = True  # no __pycache__ inside the plugin
_spec.loader.exec_module(gate_hook)
sys.dont_write_bytecode = False

MONDAY = date(2026, 11, 16)


def bash(command: str, cwd: Path) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}


def test_a_commit_asks_and_shows_the_preview(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path / "nauka", ["de:a1-a2"])
    preview = plans.set_preview(learner, catalog, ["new_per_day=20"], moment(MONDAY))
    command = f'python3 "/x/bin/vocabbot.pyz" commit --confirm {preview["token"]} --json'
    reason = gate_hook.decide(bash(command, learner.root))
    assert reason is not None
    assert "Nowe słowa dziennie: 15 → 20" in reason
    assert "plan.json" in reason
    elsewhere = gate_hook.decide(bash(command + f' --learner "{learner.root}"', tmp_path))
    assert elsewhere is not None and "Nowe słowa dziennie" in elsewhere
    assert reason.count("15 → 20") == 1 and "Prognoza" in reason
    windows = {**bash(command.replace("python3", "& python"), learner.root)}
    assert gate_hook.decide({**windows, "tool_name": "PowerShell"}) == reason
    unknown = gate_hook.decide(bash("vocabbot commit --confirm 0123456789abcdef", tmp_path))
    assert unknown == gate_hook.TEXT["unknown"]


def test_other_calls_pass(tmp_path: Path) -> None:
    for command in ("python3 vocabbot.pyz today --json", "git commit -m x", "ls"):
        assert gate_hook.decide(bash(command, tmp_path)) is None
    write = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "notes.md")}}
    assert gate_hook.decide(write) is None


def test_a_commit_through_the_connector_asks() -> None:
    call = {"tool_input": {"token": "0123456789abcdef"}}
    for name in ("mcp__vocabbot__vocab_commit", "mcp__claude_ai_VocabBot__vocab_commit"):
        assert gate_hook.decide({**call, "tool_name": name}) == gate_hook.TEXT["connector"]
    assert gate_hook.decide({**call, "tool_name": "mcp__vocabbot__vocab_answer"}) is None
    matchers = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    patterns = [item["matcher"] for item in matchers["PreToolUse"]]
    for name in ("Bash", "PowerShell", "mcp__claude_ai_VocabBot__vocab_commit", "Edit"):
        assert sum(re.fullmatch(pattern, name) is not None for pattern in patterns) == 1


def test_a_direct_write_into_a_learner_folder_asks(tmp_path: Path) -> None:
    learner = make_learner(tmp_path / "nauka", ["de:a1"])
    target = learner.root / "log" / "reviews.jsonl"
    reason = gate_hook.decide({"tool_name": "Edit", "tool_input": {"file_path": str(target)}})
    assert reason is not None and "log/reviews.jsonl" in reason


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs sh")
def test_the_shell_wrapper_runs_the_gate(tmp_path: Path) -> None:
    learner = make_learner(tmp_path / "nauka", ["de:a1"])
    target = str(learner.root / "registers" / "plan.json")
    payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": target}})
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run(
        ["sh", str(HOOKS / "gate.sh")], input=payload, capture_output=True, text=True, env=env
    )
    answer = json.loads(done.stdout)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "ask"
    quiet = subprocess.run(
        ["sh", str(HOOKS / "gate.sh")],
        input=payload,
        capture_output=True,
        text=True,
        env={**env, "VOCABBOT_HOOK": "off"},
    )
    assert quiet.stdout.strip() == ""


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs sh")
def test_without_python_the_shell_wrapper_asks_about_a_commit(tmp_path: Path) -> None:
    """No Python on the path: the wrapper answers for the gate, and only about a commit."""
    shell = str(shutil.which("sh"))
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("cat", "dirname"):
        found = str(
            shutil.which(name, path=str(Path(shell).parent) + os.pathsep + os.environ["PATH"])
        )
        script = f'#!/bin/sh\nexec "{Path(found).as_posix()}" "$@"\n'
        (tools / name).write_text(script, encoding="utf-8", newline="\n")
        (tools / name).chmod(0o755)

    def ask(tool: str, tool_input: dict[str, str], **more: str) -> str:
        payload = json.dumps({"tool_name": tool, "tool_input": tool_input})
        env = {**os.environ, "PATH": str(tools), **more}
        command = [shell, str(HOOKS / "gate.sh")]
        done = subprocess.run(command, input=payload.encode(), capture_output=True, env=env)
        return done.stdout.decode("utf-8")

    commit = {"command": "vocabbot commit --confirm 0123456789abcdef"}
    answer = json.loads(ask("Bash", commit))["hookSpecificOutput"]
    assert answer["permissionDecision"] == "ask" and "Python" in answer["permissionDecisionReason"]
    assert ask("Write", {"file_path": str(tmp_path / "a.md")}) == ""
    assert ask("Bash", commit, VOCABBOT_HOOK="off") == ""
