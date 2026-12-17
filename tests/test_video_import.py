import unittest

from wpa.video_import import capture


class VideoTests(unittest.TestCase):
    def test_repeat_gap_and_uncertainty(self):
        line = "Alpha used Protect!"
        frames = [line, line, "", line, "unparsed"]
        events = capture(frames, "demo", "regmd")["events"]
        self.assertEqual([e["kind"] for e in events], ["move", "move", "unknown"])
        self.assertEqual(events[0]["data"]["move"], "Protect")
        self.assertEqual(events[1]["evidence"]["ref"], "ms:1500")
        self.assertIsNone(events[1]["actor"])
        self.assertEqual(events[2]["data"]["text"], "unparsed")
        self.assertTrue(all(e["data"]["needs_review"] for e in events))

    def test_no_silent_empty_import(self):
        with self.assertRaises(ValueError):
            capture(["", " "], "demo", "regmd")
