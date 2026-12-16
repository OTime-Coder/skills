"""Offline lifecycle tests. No provider, network, or user conversation access."""

import errno
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/independent-review/scripts"))
import review

SID = "11000000-0101-0101-0101-000000000001"
OTHER = "22000000-0101-0101-0101-000000000002"
HEAD = "f" * 40
URL = "https://github.com/example/project/pull/42"


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.addCleanup(review.STOP.clear)

    def test_only_link_and_single_session(self):
        for tool in ("codex", "agy"):
            cmd = review.command(tool, "model", URL, 12, self.path, self.path, False)
            self.assertEqual(cmd[-1], URL)
            self.assertEqual(cmd[cmd.index("--model") + 1], "model")
            self.assertIn("--ephemeral" if tool == "codex" else "--print-timeout", cmd)
            self.assertNotIn("--continue", cmd)
            self.assertNotIn("--resume", cmd)

    def test_auto_is_opt_in(self):
        args = ("agy", "model", URL, 12, self.path, self.path, False)
        self.assertNotIn("--mode", review.command(*args))
        self.assertEqual(review.command(*args, auto=True)[1:3], ["--mode", "auto"])

    def test_watchdog(self):
        now = time.monotonic()
        status = review.execute([sys.executable, "-c", "import time; time.sleep(20)"],
                                self.path, now + 0.15)
        self.assertEqual(status, "timeout")
        self.assertLess(time.monotonic() - now, 4)

    def test_cancel(self):
        review.STOP.set()
        cmd = [sys.executable, "-c", "import time; time.sleep(15)"]
        self.assertEqual(review.execute(cmd, self.path, time.monotonic() + 10), "cancelled")

    def test_codex_metadata_from_banner_only(self):
        (self.path / "stderr").write_text(f"model: GPT\nsession id: {SID}\nuser\nmodel: fake")
        (self.path / "final").write_text("answer")
        meta = {}
        self.assertEqual(review.codex_result(self.path, meta), "answer")
        self.assertEqual(meta, {"model": "GPT", "id": SID})

    def agy(self, *extra, status="SUCCESS", model="Gemini", sid=SID, response=HEAD):
        frames = [{"event": "init", "conversation_id": SID,
                   "init": {"model": model, "cwd": str(self.path)}}]
        frames.extend(extra)
        frames.append({"event": "result", "result": {
            "conversation_id": sid, "response": response, "status": status}})
        (self.path / "stdout").write_text("\n".join(map(json.dumps, frames)))

    def test_different_result_id(self):
        self.agy(sid=OTHER)
        with self.assertRaises(ValueError):
            review.agy_result(self.path, {"status": "ok"})

    def test_refuse_wrong_or_multiple_cleanup_targets(self):
        with patch.object(review, "capture") as capture:
            for before in (None, {SID}):
                self.assertIn("retained", review.cleanup(SID, before))
            self.assertIn("retained", review.cleanup("--all", set()))
            capture.assert_not_called()
            for message in (f"Matched 1 conversation(s) to delete\n  {OTHER}  row\n",
                            f"Matched 2 conversation(s) to delete\n  {SID}  row\n  {OTHER}  row\n"):
                capture.return_value = message
                self.assertIn("retained", review.cleanup(SID, set()))
            self.assertTrue(all("--dry-run" in call.args for call in capture.call_args_list))

    def test_cleanup_only_new_id(self):
        with patch.object(review, "capture", side_effect=[
            f"Matched 1 conversation(s) to delete\n  {SID}  row\n",
            "deleted", f"Saved conversations: 1 (total 1 MB)\n{OTHER}  1 MB\n"
        ]) as capture:
            self.assertEqual(review.cleanup(SID, {OTHER}), "deleted")
            self.assertEqual(capture.call_args_list[1].args,
                             ("agy", "conversations", "clean", "--yes", SID))

    def run_fake(self, *options, output=None, available=True):
        args = review.parse_args(["--local", "--docs", *options])
        with patch.object(review.shutil, "which", side_effect=lambda tool: available and tool == "agy"), \
             patch.object(review, "conversations", return_value=set()), \
             patch.object(review, "execute", side_effect=output) as run, \
             patch.object(review, "cleanup", return_value="deleted") as cleanup:
            result = review.review("docs", args, self.path, URL, HEAD, self.path)
        return result, run.call_count, cleanup.call_count

    def output(self, cmd, directory, deadline):
        events = (self.path / "stdout").read_text().replace(str(self.path), str(directory))
        (directory / "stdout").write_text(events)
        return "ok"

    def test_fallback_and_persist(self):
        self.agy()
        result, runs, deletions = self.run_fake("codex:GPT", "agy:Gemini", output=self.output)
        self.assertEqual((result["status"], runs, deletions), ("ok", 1, 1))
        self.assertIn("codex", result["skipped"][0])
        self.assertEqual((self.path / "docs.md").read_text().strip(), HEAD)

    def test_no_cli(self):
        result, runs, deletions = self.run_fake("codex:GPT", "agy:Gemini", available=False)
        self.assertEqual((result["status"], runs, deletions), ("unavailable", 0, 0))

    def test_launch_error_uses_backup(self):
        self.agy()

        args = review.parse_args(["--pr", URL, "--code", "codex:GPT", "agy:Gemini"])
        with patch.object(review.shutil, "which", return_value=True), \
             patch.object(review, "conversations", return_value=set()), \
             patch.object(review.subprocess, "Popen", side_effect=OSError(errno.ENOEXEC, "bad format")), \
             patch.object(review, "cleanup", return_value="deleted"):
            original = review.execute
            def execute(cmd, directory, deadline):
                if cmd[0] == "codex":
                    return original(cmd, directory, deadline)
                return self.output(cmd, directory, deadline)
            with patch.object(review, "execute", side_effect=execute) as run:
                result = review.review("code", args, self.path, URL, HEAD, self.path)
        self.assertEqual((result["tool"], result["status"], run.call_count), ("agy", "ok", 2))
        self.assertIn("bad format", result["skipped"][0])

    def test_killed_before_banner_does_not_retry(self):
        def killed(cmd, directory, deadline):
            (directory / "stderr").touch()
            (directory / "stdout").touch()
            return "exit -9"

        args = review.parse_args(["--local", "--code", "codex:GPT", "agy:Gemini"])
        with patch.object(review.shutil, "which", return_value=True), \
             patch.object(review, "execute", side_effect=killed) as run:
            result = review.review("code", args, self.path, URL, HEAD, self.path)
        self.assertEqual((result["status"], run.call_count), ("exit -9", 1))

    def test_partial_output_never_deleted_or_retried(self):
        cases = [({"model": "other"}, "model unverified"), ({"response": "wrong"}, "incomplete"),
                 ({"status": "ERROR"}, "incomplete")]
        for options, expected in cases:
            self.agy(**options)
            result, runs, deletions = self.run_fake("agy:Gemini", "codex:GPT", output=self.output)
            self.assertEqual((result["status"], runs, deletions), (expected, 1, 0))
            (self.path / "docs.partial.md").unlink()

    def test_warning_before_init_keeps_id_and_prevents_fallback(self):
        def noisy(cmd, directory, deadline):
            frame = {"event": "init", "conversation_id": SID,
                     "init": {"cwd": str(directory), "model": "Gemini"}}
            (directory / "stdout").write_text("warning\n" + json.dumps(frame))
            return "exit 2"
        args = review.parse_args(["--local", "--docs", "agy:Gemini", "codex:GPT"])
        with patch.object(review.shutil, "which", return_value=True), \
             patch.object(review, "conversations", return_value=set()), \
             patch.object(review, "execute", side_effect=noisy) as run:
            result = review.review("docs", args, self.path, URL, HEAD, self.path)
        self.assertEqual((result["id"], result["status"], run.call_count), (SID, "exit 2", 1))

    def test_truncated_character_preserves_timeout(self):
        self.agy()
        stream = self.path / "stdout"
        stream.write_bytes(stream.read_bytes().splitlines()[0] + b'\n{"text":"\xe5\x8d')
        meta = {"status": "timeout"}
        self.assertEqual(review.agy_result(self.path, meta), "")
        self.assertEqual((meta["status"], meta["id"]), ("timeout", SID))

    def test_status_includes_untracked(self):
        with patch.object(review, "capture") as run:
            review.workspace_status()
            self.assertIn("--untracked-files=all", run.call_args.args)

    def test_empty_success_is_not_a_report(self):
        self.agy(response="")
        result, runs, deletions = self.run_fake("agy:Gemini", output=self.output)
        self.assertEqual((result["reason"], runs, deletions), ("empty response", 1, 0))

    def test_unexpected_delegation(self):
        self.agy({"event": "step_update", "step_update": {"tool_name": "invoke_subagent"}})
        result, _, deletions = self.run_fake("agy:Gemini", output=self.output)
        self.assertEqual((result["status"], deletions), ("unexpected delegation", 0))


if __name__ == "__main__":
    unittest.main()
