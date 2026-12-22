"""Loading one known command must leave help and usage unchanged."""

import argparse
import unittest

from lockpaths.cli import parser


def subcommands(p):
    return next(a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction))


class ParserStartupTests(unittest.TestCase):
    def test_known_commands_keep_help_usage_and_spelling(self):
        full = parser()
        for name, expected in subcommands(full).items():
            with self.subTest(command=name):
                single = parser(selected=name)
                self.assertEqual(list(subcommands(single)), [name])
                self.assertEqual(single.format_usage(), full.format_usage())
                self.assertEqual(subcommands(single)[name].format_help(), expected.format_help())
                if name == "history":
                    self.assertEqual(parser(history_only=True).format_help(), expected.format_help())

    def test_unknown_command_and_global_options_keep_complete_help(self):
        full = parser().format_help()
        for token in (None, "", "bad-command", "--", "-h", "--help", "--version"):
            with self.subTest(token=token):
                self.assertEqual(parser(selected=token).format_help(), full)
