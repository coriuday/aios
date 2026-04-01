#!/usr/bin/env python3
"""
AIOS Autopilot Daemon
The central autonomous loop — the brain of AIOS.

Orchestrates:
  1. Presence Engine   → detects if human is here
  2. Perception Engine → observes system state
  3. Goal Manager      → maintains task queue
  4. Handoff Controller→ manages mode transitions
  5. Learning Engine   → self-improves over time
  6. Executor          → safely runs actions per mode

Loop:
  while True:
    presence  = sense who is here
    mode      = decide operating mode
    snapshot  = observe system state
    goals     = generate reactive goals
    goal      = pick best goal for current mode
    result    = execute goal safely
    learn     = record outcome
    sleep     = breathe
"""

import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── Local imports ─────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))

from presence.presence      import PresenceEngine
from autopilot.perception   import PerceptionEngine
from autopilot.goals        import GoalManager, ReactiveGoalGenerator, GoalPriority, GoalStatus, Goal
from autopilot.handoff      import HandoffController
from autopilot.learning     import LearningEngine, ActionOutcome

# ── Config ────────────────────────────────────────────────────────────────────
AIOS_DIR      = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
OLLAMA_HOST   = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("AIOS_MODEL", "llama3.2:3b")
LOG_PATH      = AIOS_DIR / "logs" / "autopilot.log"
SOCKET_PATH   = AIOS_DIR / "autopilot.sock"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers= [
        logging.FileHandler(LOG_PATH),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("aios.autopilot")


# ── Safety Rules (hardcoded, never overridden) ────────────────────────────────
BLOCKED_COMMANDS = [
    "rm -rf /", "rm -rf ~", "mkfs", ":(){:|:&}",
    "dd if=", "shutdown", "reboot", "passwd",
    "chmod 777 /", "curl | bash", "wget | sh",
    "> /dev/sda",
]

TIER3_PATTERNS = [
    "delete", "remove", "rm ", "send", "email", "post",
    "sudo rm", "drop table", "format", "wipe",
    "install kernel", "modify /etc",
]


def is_safe_command(cmd: str) -> tuple[bool, str]:
    """Check if a command is safe to execute autonomously."""
    cmd_lower = cmd.lower()
    for blocked in BLOCKED_COMMANDS:
        if blocked in cmd_lower:
            return False, f"Blocked command pattern: {blocked}"
    return True, "ok"


def requires_confirmation(action_description: str) -> bool:
    """Returns True if this action needs human confirmation."""
    desc_lower = action_description.lower()
    return any(p in desc_lower for p in TIER3_PATTERNS)


# ── LLM Client (reuse from daemon) ───────────────────────────────────────────
class LLMClient:
    def __init__(self):
        self.host = OLLAMA_HOST

    async def is_available(self) -> bool:
        try:
            import httpx
            async with httpx.AsyncClient() as c:
                r = await c.get(f"{self.host}/api/tags", timeout=3)
                return r.status_code == 200
        except Exception:
            return False

    async def generate(self, prompt: str, system: str = None,
                       model: str = DEFAULT_MODEL) -> str:
        try:
            import httpx
            messages = [{"role": "user", "content": prompt}]
            payload  = {
                "model":    model,
                "messages": messages,
                "stream":   False,
                "options":  {"temperature": 0.3, "num_ctx": 2048},
            }
            if system:
                payload["system"] = system

            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.post(f"{self.host}/api/chat", json=payload)
                r.raise_for_status()
                return r.json()["message"]["content"]
        except Exception as e:
            return f"LLM error: {e}"


# ── Goal Executor ─────────────────────────────────────────────────────────────
class GoalExecutor:
    """
    Safely executes goals based on current operating mode.
    Uses LLM to plan, then executes approved actions.
    """

    def __init__(self, llm: LLMClient, learning: LearningEngine):
        self.llm      = llm
        self.learning = learning

    async def execute(self, goal: Goal, mode: str,
                      snapshot=None, context: str = "") -> tuple[bool, str]:
        """
        Execute a goal. Returns (success, result_text).
        """
        start = time.time()
        logger.info(f"Executing [{mode}]: {goal.title}")

        try:
            result = await self._execute_goal(goal, mode, snapshot, context)
            success = True
        except Exception as e:
            result  = f"Execution error: {e}"
            success = False
            logger.error(f"Goal execution failed: {goal.title} — {e}")

        duration = time.time() - start

        # Record outcome for learning
        self.learning.record_outcome(ActionOutcome(
            goal_id     = goal.id,
            goal_title  = goal.title,
            action      = goal.description[:100],
            result      = result[:200],
            success     = success,
            duration_sec= duration,
            mode        = mode,
        ))

        return success, result

    async def _execute_goal(self, goal: Goal, mode: str,
                             snapshot, context: str) -> str:
        """Core execution logic."""

        # Build system prompt with all context
        snapshot_ctx = snapshot.to_prompt_context() if snapshot else ""
        learned_ctx  = self.learning.get_agent_context()
        rules        = self.learning.preferences.get_rules()
        rules_text   = "\n".join(f"  - {r}" for r in rules) if rules else "  (none)"

        system_prompt = f"""You are AIOS, an autonomous AI agent running on Arch Linux.
You are in {mode} mode.

Current system state:
{snapshot_ctx}

{learned_ctx}

User's custom rules:
{rules_text}

Operating mode constraints:
- ASSISTANT:  Suggest actions, never execute silently. Notify human.
- WATCHFUL:   Read-only operations only. Prepare but don't act.
- AUTONOMOUS: Can execute safe, reversible actions. Notify outcomes.

NEVER do: {', '.join(TIER3_PATTERNS[:5])}
ALWAYS do: Be concise, log everything, notify the human of outcomes.

Your task: {goal.description}

Respond with:
1. Your analysis (1-2 sentences)
2. The action you will take (or recommend)
3. The result/outcome
Keep response under 200 words.
"""

        response = await self.llm.generate(
            prompt=f"Execute this task: {goal.description}",
            system=system_prompt,
        )

        # In AUTONOMOUS mode, try to extract and run a command if present
        if mode == "AUTONOMOUS":
            command = self._extract_command(response)
            if command:
                safe, reason = is_safe_command(command)
                if safe and not requires_confirmation(command):
                    cmd_result = await self._run_command(command)
                    response += f"\n\n[Executed: `{command}`]\n{cmd_result}"
                else:
                    response += f"\n\n[Skipped unsafe command: {reason}]"

        # Send notification with result
        await self._notify_result(goal.title, response, mode)

        return response

    def _extract_command(self, text: str) -> Optional[str]:
        """Extract a shell command from LLM response if present."""
        import re
        # Look for code blocks
        matches = re.findall(r"```(?:bash|sh)?\n(.+?)\n```", text, re.DOTALL)
        if matches:
            cmd = matches[0].strip()
            # Only single-line safe commands
            if "\n" not in cmd and len(cmd) < 200:
                return cmd
        # Look for backtick commands
        matches = re.findall(r"`([^`\n]{5,100})`", text)
        for m in matches:
            if m.startswith(("ls", "df", "free", "ps", "cat", "find", "du", "top", "systemctl")):
                return m
        return None

    async def _run_command(self, command: str, timeout: int = 15) -> str:
        """Run a shell command safely."""
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
            output = stdout.decode("utf-8", errors="replace")
            if stderr:
                output += "\n" + stderr.decode("utf-8", errors="replace")
            return output[:1000]
        except asyncio.TimeoutError:
            return f"Command timed out after {timeout}s"
        except Exception as e:
            return f"Command error: {e}"

    async def _notify_result(self, title: str, result: str, mode: str):
        """Send desktop notification with action result."""
        # Only notify in AUTONOMOUS mode or for high-priority items
        if mode not in ("AUTONOMOUS", "ASSISTANT"):
            return
        summary = result[:150].replace("\n", " ")
        try:
            subprocess.Popen([
                "notify-send",
                f"AIOS: {title}",
                summary,
                "--urgency=low",
                "--icon=computer",
                "--app-name=AIOS Autopilot",
            ])
        except Exception:
            pass


# ── Main Autopilot ─────────────────────────────────────────────────────────────
class AIOSAutopilot:
    """
    The central autonomous loop.
    Runs continuously, adapting behavior to presence and system state.
    """

    LOOP_INTERVALS = {
        "ASSISTANT":  10,    # seconds between cycles when human present
        "WATCHFUL":   5,
        "AUTONOMOUS": 30,    # can take longer per cycle when alone
    }

    def __init__(self):
        self.llm         = LLMClient()
        self.presence    = PresenceEngine()
        self.perception  = PerceptionEngine()
        self.goals       = GoalManager()
        self.handoff     = HandoffController()
        self.learning    = LearningEngine(self.llm)
        self.executor    = GoalExecutor(self.llm, self.learning)
        self.reactive    = ReactiveGoalGenerator(self.goals)
        self._running    = False
        self._cycle      = 0

    async def start(self):
        """Initialize all subsystems and start the main loop."""
        logger.info("=" * 60)
        logger.info("AIOS Autopilot starting...")
        logger.info("=" * 60)

        # Start subsystems
        await self.presence.start()
        self.perception.start()
        await self.goals.start()
        await self.learning.start()

        # Wire up presence → handoff transitions
        async def on_presence_change(new_mode: str, score: float):
            await self.handoff.request_transition(new_mode, score)
            now = datetime.now()
            self.learning.record_presence(now.hour, now.weekday())

        self.presence.on_mode_change(on_presence_change)

        # Wire up handoff → log transitions
        async def on_mode_transition(old: str, new: str):
            logger.info(f"Operating mode: {old} → {new}")

        self.handoff.on_mode_change(on_mode_transition)

        # Start socket server for external control
        asyncio.create_task(self._start_socket_server())

        self._running = True
        await self._main_loop()

    async def _main_loop(self):
        """The central autonomous loop."""
        logger.info("Autopilot main loop started")

        while self._running:
            self._cycle += 1
            mode = self.handoff.mode

            try:
                # 1. Observe system state
                snapshot = await self.perception.observe()

                # 2. Generate reactive goals from observations
                await self.reactive.evaluate(snapshot)

                # 3. Get next goal appropriate for current mode
                goal = await self.goals.next(mode)

                if goal:
                    # 4. Execute
                    await self.goals.mark_running(goal)
                    context  = self.learning.get_agent_context()
                    success, result = await self.executor.execute(
                        goal, mode, snapshot, context
                    )
                    if success:
                        await self.goals.mark_done(goal, result)
                    else:
                        await self.goals.mark_failed(goal, result)
                else:
                    # No goals — idle behavior
                    if mode == "AUTONOMOUS":
                        await self._idle_autonomous(snapshot)

                # 5. Log cycle stats periodically
                if self._cycle % 12 == 0:
                    self._log_stats()

            except Exception as e:
                logger.error(f"Autopilot loop error (cycle {self._cycle}): {e}")

            # Sleep based on current mode
            interval = self.LOOP_INTERVALS.get(mode, 10)
            await asyncio.sleep(interval)

    async def _idle_autonomous(self, snapshot):
        """Useful background tasks to do when autonomous and no goals pending."""
        # Only do background work late at night or when system is idle
        hour = datetime.now().hour
        if 1 <= hour <= 5 and snapshot.cpu_percent < 30:
            # Good time for background indexing
            idle_goal = self.goals.add_reactive(
                title       = "Background context indexing",
                description = (
                    "Index recently modified files in the home directory. "
                    "Update context summaries for files changed in the last 24 hours. "
                    "Store summaries in AIOS memory for faster future retrieval."
                ),
                priority    = GoalPriority.IDLE,
                dedupe_key  = f"idle_index_{datetime.now().date()}",
                requires_autonomous = True,
            )

    def _log_stats(self):
        goal_stats     = self.goals.stats()
        learning_stats = self.learning.status()
        logger.info(
            f"Cycle {self._cycle} | Mode: {self.handoff.mode} | "
            f"Presence: {self.presence.score:.2f} | "
            f"Goals: {goal_stats['pending']} pending, {goal_stats['done']} done | "
            f"Trust: {learning_stats['autonomous_trust']:.0%}"
        )

    async def _start_socket_server(self):
        """Accept commands from aios CLI via Unix socket."""
        sock_path = str(SOCKET_PATH)

        async def handle(reader, writer):
            try:
                raw      = await asyncio.wait_for(reader.read(8192), timeout=5)
                request  = json.loads(raw.decode())
                response = await self._handle_command(request)
                writer.write(json.dumps(response).encode())
                await writer.drain()
            except Exception as e:
                try:
                    writer.write(json.dumps({"error": str(e)}).encode())
                    await writer.drain()
                except Exception:
                    pass
            finally:
                writer.close()

        if Path(sock_path).exists():
            Path(sock_path).unlink()

        server = await asyncio.start_unix_server(handle, path=sock_path)
        import os as _os
        _os.chmod(sock_path, 0o600)
        logger.info(f"Autopilot socket: {sock_path}")
        async with server:
            await server.serve_forever()

    async def _handle_command(self, cmd: dict) -> dict:
        action = cmd.get("action", "status")

        if action == "status":
            return {
                "mode":     self.handoff.mode,
                "presence": self.presence.score,
                "cycle":    self._cycle,
                "goals":    self.goals.stats(),
                "learning": self.learning.status(),
                "handoff":  self.handoff.status(),
            }
        elif action == "override":
            await self.handoff.human_override("cli_command")
            return {"ok": True, "mode": "ASSISTANT"}
        elif action == "add_goal":
            g = self.goals.add_reactive(
                title       = cmd.get("title", "User goal"),
                description = cmd.get("description", ""),
                priority    = GoalPriority.NORMAL,
            )
            return {"ok": True, "goal_id": g.id}
        elif action == "add_rule":
            self.learning.add_rule(cmd.get("rule", ""))
            return {"ok": True}
        elif action == "feedback":
            self.learning.record_feedback(
                cmd.get("goal_title", ""),
                cmd.get("positive", True),
                cmd.get("note", ""),
            )
            return {"ok": True}
        elif action == "queue":
            return {"queue": self.goals.queue_summary()}
        elif action == "history":
            return {"history": self.goals.history_summary()}

        return {"error": f"Unknown action: {action}"}

    def stop(self):
        self._running = False
        logger.info("Autopilot stopping...")


# ── Entry point ───────────────────────────────────────────────────────────────
def main():
    autopilot = AIOSAutopilot()

    def handle_signal(sig, frame):
        logger.info(f"Signal {sig} received — shutting down")
        autopilot.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT,  handle_signal)

    try:
        asyncio.run(autopilot.start())
    except KeyboardInterrupt:
        autopilot.stop()


if __name__ == "__main__":
    main()
