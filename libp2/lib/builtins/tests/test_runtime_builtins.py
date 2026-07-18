#!/usr/bin/env python3

# Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
# See https://llvm.org/LICENSE.txt for license information.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception

"""Focused host and P2 checks for the standalone compiler builtins archive."""

import importlib.util
import io
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

BUILTINS = pathlib.Path(__file__).resolve().parents[1]
ROOT = BUILTINS.parents[2]
HARNESS = pathlib.Path(__file__).with_name("runtime_builtins_test.c")


def load_build_module():
    specification = importlib.util.spec_from_file_location(
        "p2llvm_build", ROOT / "build.py"
    )
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class RuntimeBuiltinsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host_cc = shutil.which(os.environ.get("CC", "clang"))

    def compile_host_test(self, directory, sanitize=False):
        common = [
            self.host_cc,
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I" + str(BUILTINS),
        ]
        if sanitize:
            common.extend(["-fsanitize=undefined", "-fno-sanitize-recover=undefined"])

        objects = []
        sources = (
            ("truncdfsf2.c", "__truncdfsf2", "p2_test_truncdfsf2"),
            ("fixdfdi.c", "__fixdfdi", "p2_test_fixdfdi"),
            ("floatdidf.c", "__floatdidf", "p2_test_floatdidf"),
        )
        for source, original, replacement in sources:
            output = pathlib.Path(directory) / (source + ".o")
            subprocess.run(
                common
                + [
                    "-D{}={}".format(original, replacement),
                    "-c",
                    str(BUILTINS / source),
                    "-o",
                    str(output),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            objects.append(output)

        executable = pathlib.Path(directory) / "runtime-builtins-test"
        subprocess.run(
            common
            + [str(HARNESS)]
            + [str(path) for path in objects]
            + ["-o", str(executable)],
            check=True,
            capture_output=True,
            text=True,
        )
        return executable

    @unittest.skipUnless(
        shutil.which(os.environ.get("CC", "clang")), "no host C compiler"
    )
    def test_host_edge_and_randomized_vectors(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = self.compile_host_test(directory)
            result = subprocess.run(
                [str(executable)], check=True, capture_output=True, text=True
            )
        self.assertIn("PASS: runtime builtin", result.stdout)

    @unittest.skipUnless(
        shutil.which(os.environ.get("CC", "clang")), "no host C compiler"
    )
    def test_host_undefined_behavior_sanitizer(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = self.compile_host_test(directory, sanitize=True)
            result = subprocess.run(
                [str(executable)],
                check=True,
                capture_output=True,
                text=True,
                env={**os.environ, "UBSAN_OPTIONS": "halt_on_error=1"},
            )
        self.assertEqual(result.stderr, "")

    def test_atomic_archive_install_and_failure_propagation(self):
        build = load_build_module()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "source.a"
            destination = root / "install" / "libcompiler_builtins.a"
            payload = b"!<arch>\nP2 deterministic archive fixture\n"
            source.write_bytes(payload)

            self.assertTrue(build.install_regular_file(str(source), str(destination)))
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o644)

            destination.write_bytes(b"stale")
            destination.chmod(0o600)
            self.assertTrue(build.install_regular_file(str(source), str(destination)))
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o644)

            errors = io.StringIO()
            with redirect_stderr(errors):
                self.assertFalse(
                    build.install_regular_file(
                        str(root / "missing.a"), str(destination)
                    )
                )
            self.assertIn("required build artifact is missing", errors.getvalue())

        arguments = ["build.py", "--skip_llvm", "--skip_libc"]
        with mock.patch.object(sys, "argv", arguments), mock.patch.object(
            build, "build_libp2", return_value=False
        ) as libp2, mock.patch.object(build, "build_libp2pp") as libp2pp:
            self.assertEqual(build.main(), 1)
            libp2.assert_called_once()
            libp2pp.assert_not_called()

    def test_p2_objects_and_archive_export_all_three_helpers(self):
        p2llvm_root = os.environ.get("P2LLVM_ROOT")
        if not p2llvm_root:
            self.skipTest("set P2LLVM_ROOT for P2 object validation")

        tools = {
            name: pathlib.Path(p2llvm_root) / "bin" / name
            for name in ("clang", "ld.lld", "llvm-ar", "llvm-nm")
        }
        if not all(path.is_file() for path in tools.values()):
            self.skipTest("P2LLVM_ROOT lacks clang, ld.lld, llvm-ar, or llvm-nm")

        with tempfile.TemporaryDirectory() as directory:
            objects = []
            for source in ("truncdfsf2.c", "fixdfdi.c", "floatdidf.c"):
                output = pathlib.Path(directory) / (source + ".o")
                subprocess.run(
                    [
                        str(tools["clang"]),
                        "--target=p2",
                        "-Oz",
                        "-ffunction-sections",
                        "-fdata-sections",
                        "-fno-exceptions",
                        "-I" + str(BUILTINS),
                        "-c",
                        str(BUILTINS / source),
                        "-o",
                        str(output),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                objects.append(output)

            archive = pathlib.Path(directory) / "libcompiler_builtins.a"
            subprocess.run(
                [str(tools["llvm-ar"]), "rcsD", str(archive)]
                + [str(path) for path in objects],
                check=True,
                capture_output=True,
                text=True,
            )
            symbols = subprocess.run(
                [str(tools["llvm-nm"]), "--defined-only", str(archive)],
                check=True,
                capture_output=True,
                text=True,
            ).stdout

            probe_source = pathlib.Path(directory) / "conversion-probe.c"
            probe_source.write_text(
                "float narrow(double value) { return value; }\n"
                "long long fix(double value) { return value; }\n"
                "double widen(long long value) { return value; }\n"
            )
            probe = pathlib.Path(directory) / "conversion-probe.o"
            subprocess.run(
                [
                    str(tools["clang"]),
                    "--target=p2",
                    "-Oz",
                    "-ffreestanding",
                    "-fno-builtin",
                    "-c",
                    str(probe_source),
                    "-o",
                    str(probe),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            before_link = subprocess.run(
                [str(tools["llvm-nm"]), "-u", str(probe)],
                check=True,
                capture_output=True,
                text=True,
            ).stdout

            linked = pathlib.Path(directory) / "conversion-linked.o"
            subprocess.run(
                [
                    str(tools["ld.lld"]),
                    "-r",
                    str(probe),
                    str(archive),
                    "-o",
                    str(linked),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            after_link = subprocess.run(
                [str(tools["llvm-nm"]), "-u", str(linked)],
                check=True,
                capture_output=True,
                text=True,
            ).stdout

        for symbol in ("__truncdfsf2", "__fixdfdi", "__floatdidf"):
            self.assertRegex(symbols, r"(?m)^\S+ T " + symbol + r"$")
            self.assertIn(symbol, before_link)
            self.assertNotIn(symbol, after_link)


if __name__ == "__main__":
    unittest.main()
