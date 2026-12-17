import unittest

from wpa.practice_capture import Session, collect


class CaptureTests(unittest.TestCase):
    def test_reconnect_dedup_and_correction(self):
        session = Session("demo", "md")
        streams = iter([iter(["A", "A"]), iter(["A", "", "A"])])
        collect(session, lambda: next(streams), str, reconnects=1, delay=0)
        self.assertEqual(len(session.events), 2)
        session.correct("frame-0", "Protect")
        self.assertEqual(session.events[2]["supersedes"], "frame-0")
        self.assertEqual(session.events[0]["data"]["text"], "A")
        self.assertEqual(session.events[2]["data"]["move"], "Protect")
        with self.assertRaises(ValueError):
            session.correct("absent", "Surf")
        self.assertEqual(len(session.events), 3)

    def test_failure_is_bounded(self):
        def disconnected():
            raise OSError("offline")

        with self.assertRaises(OSError):
            collect(Session("demo", "md"), disconnected, str, reconnects=1, delay=0)
