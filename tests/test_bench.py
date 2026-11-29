import unittest

from antik_remote.voice.bench import score_triggers


def frames(seconds, high_at=(), value=0.9):
    """Score array with `value` at the given times (seconds) and 0.0 elsewhere."""
    count = int(round(seconds / 0.08))
    scores = [0.0] * count
    for when in high_at:
        scores[int(round(when / 0.08))] = value
    return scores


class ScoreTests(unittest.TestCase):
    def test_detection_inside_window_counts_once_per_prompt(self):
        scores = frames(20, high_at=[10.5, 10.6])  # two frames within 0.1 s: one trigger after debounce
        result = score_triggers(scores, [False] * len(scores), 0.35, prompts_s=[10.0], window=(0.0, 4.0))
        self.assertEqual(result["detected"], 1)
        self.assertEqual(result["false_wakes"], 0)

    def test_trigger_outside_all_windows_is_a_false_wake(self):
        scores = frames(60, high_at=[30.0])
        result = score_triggers(scores, [False] * len(scores), 0.35, prompts_s=[10.0], window=(0.0, 4.0))
        self.assertEqual(result["detected"], 0)
        self.assertEqual(result["false_wakes"], 1)

    def test_window_edges_are_inclusive(self):
        scores = frames(30, high_at=[14.0])
        self.assertEqual(score_triggers(scores, [False] * len(scores), 0.35, [10.0], (0.0, 4.0))["detected"], 1)
        scores = frames(30, high_at=[14.4])
        self.assertEqual(score_triggers(scores, [False] * len(scores), 0.35, [10.0], (0.0, 4.0))["detected"], 0)

    def test_debounce_merges_close_triggers(self):
        scores = frames(30, high_at=[5.0, 6.0, 7.5])
        result = score_triggers(scores, [False] * len(scores), 0.35, [], (0.0, 4.0), debounce_s=2.0)
        self.assertEqual(result["false_wakes"], 2)  # 5.0 counts, 6.0 is debounced, 7.5 counts

    def test_rejected_frames_never_trigger(self):
        scores = frames(30, high_at=[10.0])
        rejected = [t == round(10.0 / 0.08) for t in range(len(scores))]
        result = score_triggers(scores, rejected, 0.35, [10.0], (0.0, 4.0))
        self.assertEqual(result["detected"], 0)
        self.assertEqual(result["false_wakes"], 0)

    def test_threshold_is_respected(self):
        scores = frames(30, high_at=[10.0], value=0.4)
        self.assertEqual(score_triggers(scores, [False] * len(scores), 0.5, [10.0], (0.0, 4.0))["detected"], 0)
        self.assertEqual(score_triggers(scores, [False] * len(scores), 0.35, [10.0], (0.0, 4.0))["detected"], 1)

    def test_tv_hours_excludes_prompt_windows(self):
        scores = [0.0] * int(3600 / 0.08)  # one hour
        result = score_triggers(scores, [False] * len(scores), 0.35, prompts_s=[100.0], window=(0.0, 4.0))
        self.assertAlmostEqual(result["tv_hours"], 1 - 4 / 3600, places=4)

    def test_length_mismatch_is_an_error(self):
        with self.assertRaises(ValueError):
            score_triggers([0.1], [False, False], 0.3, [], (0, 1))


if __name__ == "__main__":
    unittest.main()
