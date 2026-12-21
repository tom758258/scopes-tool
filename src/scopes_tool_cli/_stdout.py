"""Keep CLI stdout failures separate from command and artifact errors."""

import os
import sys
from typing import TextIO


class StdoutBrokenPipe(Exception):
    """A write or flush to CLI stdout found a closed reader."""


class CliStdout:
    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def write(self, text: str) -> int:
        try:
            return self.stream.write(text)
        except BrokenPipeError as exc:
            raise StdoutBrokenPipe(str(exc)) from exc

    def flush(self) -> None:
        try:
            self.stream.flush()
        except BrokenPipeError as exc:
            raise StdoutBrokenPipe(str(exc)) from exc

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


def silence_failed_stream(stream: TextIO) -> None:
    """Prevent Python's exit-time flush from retrying a failed descriptor."""
    try:
        fd = stream.fileno()
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), fd)
    except (AttributeError, OSError, ValueError):
        pass


def report_broken_stdout() -> None:
    try:
        print("error: stdout pipe closed", file=sys.stderr, flush=True)
    except OSError:
        silence_failed_stream(sys.stderr)
