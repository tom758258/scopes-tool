"""Keep CLI output failures separate from command and artifact errors."""

import errno
import os
import sys
from typing import TextIO


def _is_output_failure(exc: OSError) -> bool:
    """Only classify errors from standard-stream writes and flushes."""
    # Windows CRT may report a disconnected pipe as EINVAL instead of EPIPE.
    return (
        isinstance(exc, BrokenPipeError)
        or exc.errno in (errno.EPIPE, errno.ENOSPC)
        or (sys.platform == "win32" and exc.errno == errno.EINVAL)
    )


class StdoutBrokenPipe(Exception):
    """A write or flush to CLI stdout found a closed reader."""


class CliStdout:
    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def write(self, text: str) -> int:
        try:
            return self.stream.write(text)
        except OSError as exc:
            if not _is_output_failure(exc):
                raise
            raise StdoutBrokenPipe(str(exc)) from exc

    def flush(self) -> None:
        try:
            self.stream.flush()
        except OSError as exc:
            if not _is_output_failure(exc):
                raise
            raise StdoutBrokenPipe(str(exc)) from exc

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class CliStderr:
    """Discard diagnostics when stderr is absent or its reader disconnects."""

    def __init__(self, stream: TextIO | None) -> None:
        self.stream = stream

    def write(self, text: str) -> int:
        stream = self.stream
        if stream is not None:
            try:
                return stream.write(text)
            except OSError as exc:
                if not _is_output_failure(exc):
                    raise
                self.stream = None
                silence_failed_stream(stream)
        return len(text)

    def flush(self) -> None:
        stream = self.stream
        if stream is not None:
            try:
                stream.flush()
            except OSError as exc:
                if not _is_output_failure(exc):
                    raise
                self.stream = None
                silence_failed_stream(stream)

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
    if sys.stderr is None:
        return
    try:
        print("error: stdout pipe closed", file=sys.stderr, flush=True)
    except OSError:
        silence_failed_stream(sys.stderr)
