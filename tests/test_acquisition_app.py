import unittest

from fastapi import HTTPException

from acquisition_app.main import (
    STATUSES, TRANSITIONS, calculate_score, check_qualification, make_key,
)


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

    def test_dar_es_salaam_on_site_can_qualify(self):
        record = {
            "open_status": "OPEN",
            "verification_status": "VERIFIED",
            "source_url": "https://employer.example/jobs/1",
            "country": "Tanzania",
            "work_mode": "On-site",
            "location": "Dar es Salaam",
            "tanzania_eligible": "UNKNOWN",
        }
        check_qualification(record)

    def test_other_tanzanian_city_is_rejected_for_on_site(self):
        record = {
            "open_status": "OPEN",
            "verification_status": "VERIFIED",
            "source_url": "https://employer.example/jobs/1",
            "country": "Tanzania",
            "work_mode": "On-site",
            "location": "Arusha",
            "tanzania_eligible": "UNKNOWN",
        }
        with self.assertRaises(HTTPException):
            check_qualification(record)

    def test_international_remote_requires_explicit_tanzania_eligibility(self):
        record = {
            "open_status": "OPEN",
            "verification_status": "VERIFIED",
            "source_url": "https://employer.example/jobs/1",
            "country": "United Kingdom",
            "work_mode": "Remote",
            "location": "Worldwide",
            "tanzania_eligible": "UNKNOWN",
        }
        with self.assertRaises(HTTPException):
            check_qualification(record)

    def test_international_non_remote_is_rejected(self):
        record = {
            "open_status": "OPEN",
            "verification_status": "VERIFIED",
            "source_url": "https://employer.example/jobs/1",
            "country": "United Kingdom",
            "work_mode": "Hybrid",
            "location": "London",
            "tanzania_eligible": "YES",
        }
        with self.assertRaises(HTTPException):
            check_qualification(record)

    def test_every_status_has_a_transition_definition(self):
        self.assertEqual(set(STATUSES), set(TRANSITIONS))


if __name__ == "__main__":
    unittest.main()
