"""Ask Codex for its own SessionStart verdict. Never auto-approve a hook."""

import json
from pathlib import Path
import subprocess


def verdict() -> str:
    with subprocess.Popen(
        ["codex", "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as child:

        def send(data):
            child.stdin.write(json.dumps(data) + "\n")
            child.stdin.flush()

        def call(number, method, params):
            send(dict(jsonrpc="2.0", id=number, method=method, params=params))
            for line in child.stdout:
                message = json.loads(line)
                if message.get("id") == number:
                    return message["result"]
            raise ValueError("Codex app server closed")

        try:
            call(
                1,
                "initialize",
                dict(
                    clientInfo={"name": "codermantle", "title": "CoderMantle", "version": "0.1.0"},
                    capabilities={"experimentalApi": True},
                ),
            )
            send(dict(method="initialized"))
            result = call(2, "hooks/list", {"cwds": [str(Path.cwd())]})
            for item in result.get("data", []):
                for key, entries in item.items():
                    if key == "warnings" or not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if (
                            isinstance(entry, dict)
                            and entry.get("pluginId") == "episodic-memory@episodic-memory-dev"
                            and entry.get("eventName") == "sessionStart"
                            and entry.get("enabled")
                        ):
                            return entry.get("trustStatus", "unknown")
            return "missing or disabled"
        finally:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()


if __name__ == "__main__":
    print(verdict())
