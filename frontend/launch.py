"""Start the local web service once, wait for MCP discovery, then open the chat."""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time
import webbrowser
from urllib.request import urlopen

FRONTEND = Path(__file__).resolve().parent
URL = "http://127.0.0.1:8765"


def ready():
    try:
        with urlopen(URL + "/api/status", timeout=1) as response:
            return json.load(response).get("app") == "mcp-agent"
    except (OSError, ValueError, AttributeError):
        return False


def launch():
    if not ready():
        if not (FRONTEND / "dist" / "index.html").is_file():
            raise RuntimeError("Build the app first. See frontend/README.md.")
        log = FRONTEND / "data" / "server.log"
        log.parent.mkdir(exist_ok=True)
        with log.open("w", encoding="utf-8") as output:
            child = subprocess.Popen(
                [str(Path(sys.executable).with_name("python.exe")), "-B", "-m", "frontend.api"],
                cwd=FRONTEND.parent,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        for _ in range(120):
            if ready():
                break
            if child.poll() is not None:
                raise RuntimeError(f"Could not start the agent. See {log}")
            time.sleep(0.25)
        else:
            raise RuntimeError(f"Timed out waiting for the agent. See {log}")
    webbrowser.open(URL)


if __name__ == "__main__":
    try:
        launch()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(0, str(exc), "MCP Agent", 16)
