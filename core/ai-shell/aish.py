#!/usr/bin/env python3
"""
aish — AIOS AI Shell
Natural language interface to your system.
Usage: aish "what processes are using the most memory"
       aish --voice
       aish --code "write a flask hello world"
"""

import argparse
import json
import os
import socket
import sys
from pathlib import Path

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.text import Text
    RICH = True
except ImportError:
    RICH = False

SOCKET_PATH = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios")) / "daemon.sock"
console     = Console() if RICH else None


def send_to_daemon(payload: dict) -> dict:
    """Send a request to the AIOS daemon via Unix socket."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(str(SOCKET_PATH))
        sock.sendall(json.dumps(payload).encode("utf-8"))
        sock.shutdown(socket.SHUT_WR)

        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
        raw = b"".join(chunks)
        return json.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        return {"error": "AIOS daemon not running. Start with: systemctl start aios-daemon"}
    except ConnectionRefusedError:
        return {"error": "AIOS daemon refused connection. Try: systemctl restart aios-daemon"}
    except Exception as e:
        return {"error": str(e)}
    finally:
        sock.close()


def query(prompt: str, model: str = None) -> None:
    """Send a natural language query to AIOS."""
    payload = {"action": "query", "prompt": prompt}
    if model:
        payload["model"] = model

    if RICH:
        with console.status("[cyan]Thinking...[/cyan]", spinner="dots"):
            result = send_to_daemon(payload)
    else:
        print("Thinking...", file=sys.stderr)
        result = send_to_daemon(payload)

    if "error" in result:
        print_error(result["error"])
        return

    response = result.get("response", "")
    model_used = result.get("model", "unknown")

    if RICH:
        console.print(Panel(
            Markdown(response),
            title=f"[cyan]AIOS[/cyan] [dim]({model_used})[/dim]",
            border_style="cyan",
            padding=(0, 1),
        ))
    else:
        print(f"\n[AIOS ({model_used})]\n{response}\n")


def interactive_mode() -> None:
    """Start interactive REPL session."""
    if RICH:
        console.print(Panel(
            "[bold cyan]AIOS Interactive Shell[/bold cyan]\n"
            "Type your queries in natural language.\n"
            "Commands: [dim]/exit, /status, /models, /clear, /memory[/dim]",
            border_style="cyan",
        ))
    else:
        print("AIOS Interactive Shell — type /exit to quit")

    while True:
        try:
            if RICH:
                prompt_text = console.input("[cyan]❯[/cyan] ")
            else:
                prompt_text = input("aios> ")
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break

        if not prompt_text.strip():
            continue

        # Handle special commands
        cmd = prompt_text.strip().lower()
        if cmd in ("/exit", "/quit", "exit", "quit"):
            print("Goodbye!")
            break
        elif cmd == "/status":
            show_status()
        elif cmd == "/models":
            show_models()
        elif cmd == "/memory":
            show_memory()
        elif cmd == "/clear":
            os.system("clear")
        else:
            query(prompt_text)


def show_status() -> None:
    result = send_to_daemon({"action": "status"})
    if "error" in result:
        print_error(result["error"])
        return
    if RICH:
        status = result.get("status", "unknown")
        color = "green" if status == "running" else "red"
        console.print(f"[{color}]● AIOS Daemon:[/{color}] {status}")
        console.print(f"  Uptime:        {result.get('uptime', 'N/A')}")
        console.print(f"  Ollama:        {result.get('ollama', 'unknown')}")
        console.print(f"  Default model: {result.get('default_model', 'N/A')}")
        models = result.get("models", [])
        if models:
            console.print(f"  Loaded models: {', '.join(models)}")
    else:
        print(json.dumps(result, indent=2))


def show_models() -> None:
    result = send_to_daemon({"action": "models"})
    if "error" in result:
        print_error(result["error"])
        return
    models = result.get("models", [])
    if RICH:
        console.print("[bold]Available Models:[/bold]")
        for m in models:
            console.print(f"  • {m}")
    else:
        for m in models:
            print(f"  {m}")


def show_memory(limit: int = 10) -> None:
    result = send_to_daemon({"action": "memory", "op": "list"})
    if "error" in result:
        print_error(result["error"])
        return
    interactions = result.get("interactions", [])
    if RICH:
        console.print(f"\n[bold]Recent Interactions ({len(interactions)}):[/bold]")
        for i in interactions[-limit:]:
            role  = i["role"]
            color = "cyan" if role == "assistant" else "green"
            ts    = i.get("timestamp", "")[:19]
            content = i["content"][:120] + ("..." if len(i["content"]) > 120 else "")
            console.print(f"  [{color}]{role:10}[/{color}] [dim]{ts}[/dim]  {content}")
    else:
        for i in interactions[-limit:]:
            print(f"{i['role']}: {i['content'][:80]}")


def voice_mode() -> None:
    """Voice input mode using Whisper."""
    try:
        import sounddevice as sd
        import numpy as np
        import whisper
    except ImportError:
        print_error("Voice mode requires: pip install sounddevice numpy openai-whisper")
        return

    print("Loading Whisper model...")
    model = whisper.load_model("base")
    print("Voice mode active — press Ctrl+C to stop")

    SAMPLE_RATE = 16000
    DURATION    = 5  # seconds

    while True:
        try:
            print("\n[Listening... speak now]")
            audio = sd.rec(
                int(DURATION * SAMPLE_RATE),
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
            )
            sd.wait()
            audio_data = audio.flatten()

            result = model.transcribe(audio_data, language="en")
            transcript = result["text"].strip()

            if transcript:
                print(f"You: {transcript}")
                query(transcript)
        except KeyboardInterrupt:
            print("\nVoice mode ended.")
            break


def print_error(msg: str) -> None:
    if RICH:
        console.print(f"[red]Error:[/red] {msg}")
    else:
        print(f"Error: {msg}", file=sys.stderr)


# ── CLI ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        prog="aish",
        description="AIOS AI Shell — natural language interface to your system",
    )
    parser.add_argument("prompt", nargs="*", help="Natural language query")
    parser.add_argument("-m", "--model", help="Model to use (default: from config)")
    parser.add_argument("-i", "--interactive", action="store_true", help="Interactive mode")
    parser.add_argument("-v", "--voice", action="store_true", help="Voice input mode")
    parser.add_argument("--status", action="store_true", help="Show AIOS status")
    parser.add_argument("--models", action="store_true", help="List available models")
    parser.add_argument("--memory", action="store_true", help="Show conversation memory")
    parser.add_argument("--code", action="store_true", help="Code generation mode (uses code model)")

    args = parser.parse_args()

    if args.status:
        show_status()
    elif args.models:
        show_models()
    elif args.memory:
        show_memory()
    elif args.voice:
        voice_mode()
    elif args.interactive or not args.prompt:
        interactive_mode()
    else:
        prompt = " ".join(args.prompt)
        model  = args.model
        if args.code and not model:
            model = os.environ.get("AIOS_CODE_MODEL", "qwen2.5-coder:7b")
        query(prompt, model=model)


if __name__ == "__main__":
    main()
