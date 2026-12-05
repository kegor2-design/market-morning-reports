import unittest

from universal_agent.autonomous_loop_fixture import normalize_allocations


class AutonomousLoopFixtureTests(unittest.TestCase):
    def test_integer_weights_are_normalized_without_truncation(self):
        self.assertEqual(normalize_allocations([2, 3, 5]), [0.2, 0.3, 0.5])
        self.assertAlmostEqual(sum(normalize_allocations([1, 1, 1])), 1.0)

    def test_invalid_weights_are_rejected(self):
        for weights in ([], [0, 1], [-1, 2], [True, 1], ["1", 2]):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                normalize_allocations(weights)


if __name__ == "__main__":
    unittest.main()
