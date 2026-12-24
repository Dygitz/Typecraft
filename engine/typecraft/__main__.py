"""Run an offline Typecraft session with python -m typecraft."""

import argparse
import json
import sys
from pathlib import Path

from .compiler import compile_font
from .document import Document, History
from .prompt import plan


class Session:
    """Commit a turn only after the candidate compiles successfully."""

    def __init__(self):
        self.history = History(Document("Untitled"))
        self._ttf = None

    def edit(self, text: str) -> int:
        revision = self.history.revision
        current = self.history.at(revision)
        operations = plan(text, current.to_dict())
        candidate = current.apply(operations)
        data = compile_font(candidate.to_dict())
        self.history.apply(operations, expected_revision=revision)
        self._ttf = data
        return self.history.revision

    def move(self, *, redo: bool) -> None:
        action = self.history.redo if redo else self.history.undo
        action(expected_revision=self.history.revision)
        self._ttf = None

    def export(self, path: Path) -> None:
        fmt = path.suffix.lower().lstrip(".")
        if fmt not in ("ttf", "woff2"):
            raise ValueError("Choose a .ttf or .woff2 destination")
        if fmt == "ttf" and self._ttf is not None:
            data = self._ttf
        else:
            data = compile_font(self.history.current.to_dict(), fmt)
        # Exclusive creation protects existing fonts, including case-insensitive paths.
        with path.open("xb") as output:
            output.write(data)

    def describe(self) -> str:
        return f"Revision {self.history.revision}  {json.dumps(self.history.current.to_dict())}"


_HELP = """Enter an edit, for example:
  Create a geometric font called Orbit
  Tilt the R by 12 degrees
  Make it 15% wider and slightly heavier

/show   /undo   /redo   /export Orbit.ttf   /export Orbit.woff2   /quit
History lasts for this session. Export to a new filename before quitting."""


def interactive(session: Session) -> int:
    print(_HELP)
    while True:
        try:
            line = input("typecraft> ").strip()
        except EOFError:
            return 0
        if not line:
            continue
        try:
            if line == "/quit":
                return 0
            if line == "/help":
                print(_HELP)
                continue
            if line.startswith("/export "):
                path = Path(line[8:].strip()).expanduser()
                session.export(path)
                print(f"Exported revision {session.history.revision} to {path}")
                continue
            if line in ("/undo", "/redo"):
                session.move(redo=line == "/redo")
            elif line != "/show":
                if line.startswith("/"):
                    raise ValueError("Unknown command. Use /help for examples.")
                session.edit(line)
            print(session.describe())
        except (OSError, ValueError, RuntimeError) as error:
            print(f"Error: {error}", file=sys.stderr)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Design and export a font locally.")
    parser.add_argument("-p", "--prompt", action="append", help="An edit. Repeat in order.")
    parser.add_argument("-o", "--output", type=Path, help="New TTF or WOFF2 file.")
    args = parser.parse_args(argv)
    if bool(args.prompt) != bool(args.output):
        parser.error("Use both --prompt and --output, or neither for an interactive session.")
    session = Session()
    try:
        if not args.prompt:
            return interactive(session)
        for text in args.prompt:
            session.edit(text)
            print(session.describe())
        session.export(args.output)
        print(f"Exported to {args.output}")
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
