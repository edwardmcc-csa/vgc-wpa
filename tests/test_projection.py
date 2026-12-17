import json
import unittest

from wpa.battle_events import project_capture, validate_capture


def event(key, turn, method, prior=None):
    row = {
        "id": key,
        "turn": turn,
        "kind": "unknown",
        "actor": None,
        "targets": None,
        "data": {"text": key},
        "evidence": {"method": method, "confidence": 0.5, "ref": key},
    }
    if prior:
        row["supersedes"] = prior
    return row


class ProjectionTests(unittest.TestCase):
    def test_round_trip_and_chained_replacement(self):
        sources = [("showdown", "protocol"), ("iphone", "ocr"), ("switch", "vision")]
        for source, method in sources:
            events = [event("a", 1, method), event("b", 2, method)]
            events += [event("c", 1, "manual", "a"), event("d", 1, "manual", "c")]
            raw = dict(
                version=1, game_id="g", format="md", source=source, events=events
            )
            frozen = json.dumps(raw)
            view = project_capture(json.loads(frozen))
            validate_capture(view)
            self.assertEqual([e["id"] for e in view["events"]], ["d", "b"])
            self.assertEqual(view, project_capture(view))
            self.assertEqual(json.dumps(raw), frozen)

    def test_rejects_competing_edits(self):
        rows = [event("a", 1, "ocr"), event("b", 1, "manual", "a")]
        rows.append(event("c", 1, "manual", "a"))
        with self.assertRaises(ValueError):
            raw = dict(
                version=1, game_id="g", format="md", source="iphone", events=rows
            )
            project_capture(raw)
