import tempfile
import unittest
from pathlib import Path

from universal_agent import adaptive_research as ar


class AdaptiveResearchTest(unittest.TestCase):
    def test_template_is_incremental_and_five_session(self):
        self.assertEqual(ar.HORIZON, 5)
        self.assertEqual(ar.TEMPLATES["VOLATILITY_DRAWDOWN_INCREMENTAL"],
                         (("volatility20", "drawdown60"), ("volatility20",)))
        self.assertNotEqual(ar.TEMPLATES["VOLATILITY_DRAWDOWN_INCREMENTAL"],
                            ar.TEMPLATES["KOSDAQ_RELATIVE_INCREMENTAL"])

    def test_episode_clustering_merges_touching_windows(self):
        labels = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1]
        self.assertEqual(ar._episodes(labels), [[0, 5], [11]])

    def test_laplace_frequency_does_not_read_validation_labels(self):
        train = [{"target": 0, "volatility20": .1}, {"target": 1, "volatility20": .2},
                 {"target": 0, "volatility20": .3}]
        cuts, probs, prior = ar._fit(train, ("volatility20",))
        rows = [{"target": 0, "volatility20": .1}, {"target": 1, "volatility20": .1}]
        first = ar._predict(rows, ("volatility20",), cuts, probs, prior)
        rows[0]["target"], rows[1]["target"] = 1, 0
        self.assertEqual(first, ar._predict(rows, ("volatility20",), cuts, probs, prior))
        self.assertIn(2, {key[0] for key in probs})
        self.assertEqual(probs[(2,)], (0 + 2) / (1 + 4))

    def test_average_precision_groups_ties(self):
        self.assertAlmostEqual(ar._average_precision([1, 0, 1], [.5, .5, .1]),
                               (0.5 + 2/3) / 2)

    def test_block_bootstrap_is_deterministic(self):
        labels = [0, 1, 0, 0, 1, 0]
        candidate = [.1, .4, .2, .1, .3, .1]
        baseline = [.2] * 6
        self.assertEqual(ar._bootstrap(labels, candidate, baseline, 7),
                         ar._bootstrap(labels, candidate, baseline, 7))


if __name__ == "__main__":
    unittest.main()
