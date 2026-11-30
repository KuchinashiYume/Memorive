"""Deny model processes and model-server connections during an explicit cold-open test."""
import os
from pathlib import Path
import sys

if os.environ.get("MEMORIVE_TEST_COLD_OPEN") == "1":
    ports = {int(value) for value in os.environ["MEMORIVE_TEST_MODEL_PORTS"].split(",") if value}
    executables = {Path(value).name.lower() for value in
                   os.environ.get("MEMORIVE_TEST_MODEL_PROGRAMS", "").split(os.pathsep) if value}
    executables.update({"codex.exe", "claude.exe", "ollama.exe", "codex", "claude", "ollama"})

    def offline(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple):
            host, port = args[1][:2]
            if host not in {"localhost", "127.0.0.1", "::1"} or port in ports:
                raise OSError("model endpoint unavailable during fixture readback")
        if event == "subprocess.Popen" and args[0] and Path(os.fsdecode(args[0])).name.lower() in executables:
            raise OSError("model program unavailable during fixture readback")

    sys.addaudithook(offline)
