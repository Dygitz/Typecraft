"""Run an offline Typecraft session with python -m typecraft."""

import argparse
import json
import sys
from pathlib import Path

from . import project
from .compiler import compile_font
from .document import Document, History
from .prompt import plan


class Session:
    """Commit a turn only after the candidate compiles successfully."""

    def __init__(self):
        self.history = History(Document("Untitled"))
        self._ttf = None
        self._report = {}

    def edit(self, text: str) -> int:
        revision = self.history.revision
        current = self.history.at(revision)
        operations = plan(text, current.to_dict())
        candidate = current.apply(operations)
        report = {}
        data = compile_font(candidate.to_dict(), report=report)
        self.history.apply(operations, expected_revision=revision, prompt=text)
        self._ttf = data
        self._report = report
        return self.history.revision

    def move(self, *, redo: bool) -> None:
        action = self.history.redo if redo else self.history.undo
        action(expected_revision=self.history.revision)
        self._ttf = None

    def open(self, path: Path) -> None:
        self.history = project.load(path)
        self._ttf = None

    def restore(self, revision: int) -> None:
        self.history.restore(revision, expected_revision=self.history.revision)
        self._ttf = None

    def export(self, path: Path, *, variable: bool = False) -> dict:
        fmt = path.suffix.lower().lstrip(".")
        if variable:
            if fmt not in ("ttf", "woff2"):
                raise ValueError("Choose .ttf or .woff2 for a variable font")
            fmt = "v" + fmt
        elif fmt not in ("ttf", "otf", "woff2"):
            raise ValueError("Choose a .ttf, .otf or .woff2 destination")
        if fmt == "ttf" and self._ttf is not None:
            data, report = self._ttf, self._report
        else:
            report = {}
            data = compile_font(self.history.current.to_dict(), fmt, report=report)
        # Exclusive creation protects existing fonts, including case-insensitive paths.
        with path.open("xb") as output:
            output.write(data)
        return report

    def describe(self) -> str:
        return f"Revision {self.history.revision}  {json.dumps(self.history.current.to_dict())}"


_HELP = """Enter an edit, for example:
  Create a geometric font called Orbit
  Tilt the R by 12 degrees
  Make it 15% wider and slightly heavier

/show   /undo   /redo   /export Orbit.ttf   /export Orbit.otf   /export Orbit.woff2   /quit
/export-variable Orbit-Variable.ttf   /export-variable Orbit-Variable.woff2
/save Orbit.typecraft   /open Orbit.typecraft   /restore 2
Use /save-chat to include successful prompts. Save before opening another project."""


def _export(session: Session, path: Path, variable: bool) -> None:
    report = session.export(path, variable=variable)
    print(f"Exported revision {session.history.revision} to {path}")
    if report:
        print(f"{report['format']} · {report['checks']} validation checks")
        for warning in report["warnings"]:
            print(f"Warning: {warning}", file=sys.stderr)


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
            command, _, argument = line.partition(" ")
            if command in ("/save", "/save-chat", "/save-dir", "/open", "/restore"):
                if not argument.strip():
                    raise ValueError(f"Missing argument for {command}")
                if command == "/restore":
                    session.restore(int(argument))
                elif command == "/open":
                    session.open(Path(argument.strip()).expanduser())
                else:
                    path = Path(argument.strip()).expanduser()
                    project.save(path, session.history, directory=command == "/save-dir",
                                 include_chat=command == "/save-chat")
                    print(f"Saved revision {session.history.revision} to {path}")
                    continue
            elif command in ("/export", "/export-variable"):
                path = Path(argument.strip()).expanduser()
                _export(session, path, variable=command == "/export-variable")
                continue
            elif line in ("/undo", "/redo"):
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
    parser.add_argument("-o", "--output", type=Path, help="New TTF, OTF or WOFF2 file.")
    parser.add_argument("--variable", action="store_true", help="Build variable TTF or WOFF2 (400–700).")
    args = parser.parse_args(argv)
    if bool(args.prompt) != bool(args.output):
        parser.error("Use both --prompt and --output, or neither for an interactive session.")
    if args.variable and not args.output:
        parser.error("Use --variable with --output and --prompt.")
    session = Session()
    try:
        if not args.prompt:
            return interactive(session)
        for text in args.prompt:
            session.edit(text)
            print(session.describe())
        _export(session, args.output, variable=args.variable)
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
