import unittest

from acquisition_app.main import STATUSES, TRANSITIONS, calculate_score, make_key


class AcquisitionEngineTests(unittest.TestCase):
    def test_weighted_score_caps_at_100(self):
        values = {
            "candidate_fit": 10,
            "evidence_confidence": 10,
            "financial_value": 10,
            "win_likelihood": 10,
            "time_to_income": 10,
            "effort_efficiency": 10,
            "risk_control": 10,
        }
        self.assertEqual(calculate_score(values), 100.0)

    def test_zero_score_is_zero(self):
        self.assertEqual(calculate_score({}), 0.0)

    def test_identity_key_is_stable_for_whitespace_and_case(self):
        first = make_key("Employment", "Finance Officer", "Example Ltd", "https://example.com/job")
        second = make_key(" employment ", "FINANCE OFFICER", " example ltd ", "https://example.com/job")
        self.assertEqual(first, second)

    def test_every_status_has_a_transition_definition(self):
        self.assertEqual(set(STATUSES), set(TRANSITIONS))


if __name__ == "__main__":
    unittest.main()
