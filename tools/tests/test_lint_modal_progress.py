import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "lint-modal-progress"


class ModalProgressTests(unittest.TestCase):
    def lint(self, sources, *, json_output=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for name, source in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", TOOL, "--root", root, "--json" if json_output else "--ci"], capture_output=True, encoding="utf-8")
            self.assertEqual(result.stderr, "")
            if not json_output:
                return result.returncode, result.stdout
            return result.returncode, [(use["path"], use["pattern"], use["line"]) for use in json.loads(result.stdout)["uses"]]

    def test_wrapped_and_single_line_uses_fail(self):
        path = "packages/Demo/Sources/Demo/Demo.swift"
        code, uses = self.lint({path: (
            "func start() {\n"
            "    ProgressModalExternal\n        .presentProgress(1)\n"
            "    ProgressModalExternal.\n        presentProgress(2)\n"
            "    ProgressModalExternal.presentProgress(3)\n"
            "    showModalProgress(signal)\n"
            "}\n"
        )})
        self.assertEqual(code, 1)
        self.assertEqual(uses, [(path, "ProgressModalExternal.presentProgress", line) for line in (2, 4, 6)]
                         + [(path, "showModalProgress", 7)])

    def test_swift_comments_and_literals_pass(self):
        path = "packages/Demo/Sources/Demo/Demo.swift"
        code, uses = self.lint({path: (
            "// showModalProgress(signal)\n"
            "/* runModalProgress /* walletModalProgress */ runStickerProgress */\n"
            "let message = \"SettingsSaveOperation\"\n"
            "let raw = #\"ProgressModalExternal.presentProgress(1)\"#\n"
            "let multiline = \"\"\"\n"
            "    showModalProgress(signal)\n"
            "    ProgressModalExternal.presentProgress(2)\n"
            "    \"\"\"\n"
        ), "packages/CallsUI/Sources/CallsUI/Demo.swift": (
            "// withProgress { }\n"
            "let raw = #\"withProgress { }\"#\n"
        )})
        self.assertEqual((code, uses), (0, []))

    def test_calls_in_interpolation_and_between_comments_fail(self):
        path = "packages/Demo/Sources/Demo/Demo.swift"
        code, uses = self.lint({path: (
            "let message = \"showModalProgress \\(runModalProgress(signal))\"\n"
            "let raw = #\"walletModalProgress \\#(runStickerProgress(signal))\"#\n"
            "ProgressModalExternal /* a comment */\n"
            "    .presentProgress(1)\n"
            "/* showModalProgress(signal) */ showModalProgress(signal)\n"
        )})
        self.assertEqual(code, 1)
        self.assertEqual(uses, [
            (path, "ProgressModalExternal.presentProgress", 3),
            (path, "runModalProgress", 1),
            (path, "runStickerProgress", 2),
            (path, "showModalProgress", 5),
        ])

    def test_loom_and_calls_scope_are_unchanged(self):
        calls = "packages/CallsUI/Sources/CallsUI/Demo.swift"
        loom = "packages/Demo/Sources/Demo/Demo.loom"
        code, uses = self.lint({
            calls: "// withProgress\nwithProgress { }\n",
            loom: "ui.progress\n",
            "packages/Demo/Sources/Demo/Demo.swift": "withProgress { }\n",
            "packages/Loom/Ignore.swift": "showModalProgress(signal)\n",
            "packages/Demo/Tests/DemoTests/DemoTests.swift": "showModalProgress(signal)\n",
            "packages/Demo/Sources/Demo/Ignore.test.loom": "ui.progress\n",
            "packages/Demo/Sources/Demo/Ignore.mock.loom": "ui.progress\n",
        })
        self.assertEqual(code, 1)
        self.assertEqual(uses, [(calls, "withProgress", 2), (loom, "ui.progress", 1)])

    def test_human_diagnostics_keep_original_source(self):
        path = "packages/Demo/Sources/Demo/Demo.swift"
        code, output = self.lint({path: (
            "// showModalProgress(signal)\n"
            "ProgressModalExternal /* explanation */\n"
            "    .presentProgress(1)\n"
        )}, json_output=False)
        self.assertEqual(code, 1)
        self.assertIn(f"{path}:2: [ProgressModalExternal.presentProgress] "
                      "ProgressModalExternal /* explanation */ .presentProgress(1)", output)
        self.assertIn("modal progress: 1 uses (allowed 0)", output)

    def test_unrelated_calls_and_tests_pass(self):
        code, uses = self.lint({
            "packages/Demo/Sources/Demo/Demo.swift": "Toast\n    .presentProgress(1)\nwithProgress { }\n",
            "packages/Demo/Tests/DemoTests/DemoTests.swift": "ProgressModalExternal\n    .presentProgress(1)\n",
        })
        self.assertEqual((code, uses), (0, []))


if __name__ == "__main__":
    unittest.main()
