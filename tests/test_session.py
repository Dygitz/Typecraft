import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from typecraft.__main__ import Session, main


class SessionTests(unittest.TestCase):
    @patch("typecraft.__main__.compile_font")
    def test_failed_turn_keeps_last_good_bytes(self, build):
        session = Session()
        build.side_effect = [b"initial", RuntimeError("failed validation")]
        session.edit("Create a geometric font called Orbit")
        with self.assertRaises(RuntimeError):
            session.edit("Make it wider")
        with self.assertRaises(ValueError):
            session.edit("Make it glitter")
        self.assertEqual(session.history.revision, 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "font.ttf"
            session.export(path)
            self.assertEqual(path.read_bytes(), b"initial")
            with self.assertRaises(FileExistsError):
                session.export(path)
            with self.assertRaises(ValueError):
                session.export(path.with_suffix(".svg"))
        self.assertEqual(build.call_count, 2)

    @patch("typecraft.__main__.compile_font", return_value=b"proof")
    def test_history_and_interactive_export(self, build):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Office Sans.woff2"
            lines = ["Use rounded", "Make it wider", "/undo", "/show", "/redo",
                     "/bad-command", f"/export {path}", "/quit"]
            output, errors = io.StringIO(), io.StringIO()
            with patch("builtins.input", side_effect=lines), redirect_stdout(output), redirect_stderr(errors):
                self.assertEqual(main([]), 0)
            self.assertIn("Revision 3", output.getvalue())
            self.assertIn("Unknown command", errors.getvalue())
            self.assertEqual(path.read_bytes(), b"proof")
            design, fmt = build.call_args.args
            self.assertEqual(fmt, "woff2")
            self.assertEqual(design["design"]["width"], 1.1)

    def test_variable_and_opentype_destinations_with_reports(self):
        def compile_sample(doc, fmt="ttf", *, report):
            report.update(format=fmt, checks=4, warnings=["Layout"] if fmt == "vttf" else [])
            return fmt.encode()

        with tempfile.TemporaryDirectory() as folder, patch("typecraft.__main__.compile_font", compile_sample):
            output, errors = io.StringIO(), io.StringIO()
            ttf = Path(folder) / "Axis.ttf"
            web = ttf.with_suffix(".woff2")
            otf = ttf.with_suffix(".otf")
            lines = ["Use technical", f"/export-variable {web}", f"/export {otf}", "/quit"]
            with redirect_stdout(output), redirect_stderr(errors), patch("builtins.input", side_effect=lines):
                self.assertEqual(main(["-p", "Use technical", "--variable", "-o", str(ttf)]), 0)
                self.assertEqual(main([]), 0)
            self.assertIn("4 validation checks", output.getvalue())
            self.assertIn("Warning: Layout", errors.getvalue())
            self.assertEqual(ttf.read_bytes(), b"vttf")
            self.assertEqual(web.read_bytes(), b"vwoff2")
            self.assertEqual(otf.read_bytes(), b"otf")
            with self.assertRaisesRegex(ValueError, "variable"):
                Session().export(otf, variable=True)

    @patch("typecraft.__main__.compile_font", return_value=b"sample")
    def test_batch_invalid_turn_writes_nothing(self, _build):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.ttf"
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["-p", "Use slab", "-p", "?", "-o", str(path)]), 1)
            self.assertFalse(path.exists())


@unittest.skipUnless(find_spec("pc") and find_spec("fontcel"), "See docs/compiler.md")
class SessionIntegrationTests(unittest.TestCase):
    def test_r_survives_widening_and_both_exports(self):
        from fontTools.ttLib import TTFont
        from typecraft.compiler import compile_font

        session = Session()
        session.edit("Create a geometric font called Orbit")
        session.edit("Tilt the R by 12 degrees")
        session.edit("Make it 15% wider and slightly heavier")
        recipe = session.history.current.to_dict()
        self.assertEqual(recipe["design"]["width"], 1.15)
        control = compile_font(recipe | {"overrides": []})
        with tempfile.TemporaryDirectory() as directory:
            ttf = Path(directory) / "Orbit.ttf"
            woff = ttf.with_suffix(".woff2")
            session.export(ttf)
            session.export(woff)
            with TTFont(ttf) as a, TTFont(woff) as b, TTFont(io.BytesIO(control)) as base:
                self.assertEqual(a["name"].getDebugName(1), "Orbit")
                self.assertEqual(a.getBestCmap(), b.getBestCmap())
                self.assertEqual(a["glyf"]["R"].coordinates, b["glyf"]["R"].coordinates)
                self.assertNotEqual(a["glyf"]["R"].coordinates, base["glyf"]["R"].coordinates)
                self.assertEqual(a["glyf"]["O"].coordinates, base["glyf"]["O"].coordinates)
