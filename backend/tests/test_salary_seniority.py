"""Salary extraction + seniority parsing tests."""

from app.services.jobsources.salary import extract_salary
from app.services.jobsources.seniority import parse_level


class TestSalary:
    def test_range_line(self) -> None:
        sal = extract_salary("Pay Range\n$150,000 - $180,000\nGreat benefits")
        assert sal is not None
        assert sal.min == 150000 and sal.max == 180000
        assert sal.period == "annual"

    def test_k_suffix(self) -> None:
        sal = extract_salary("The salary range is $125k to $165k for this role.")
        assert sal is not None and sal.min == 125000 and sal.max == 165000

    def test_context_required_avoids_noise(self) -> None:
        # Two dollar amounts but no comp context and implausible as pay.
        assert extract_salary("Copay is $20 and fee is $35 per visit") is None

    def test_no_salary(self) -> None:
        assert extract_salary("Just a job description with no pay info.") is None
        assert extract_salary(None) is None


class TestSeniority:
    def test_levels(self) -> None:
        assert parse_level("Vice President - Early Detection").key == "vp"
        assert parse_level("Senior Director - Software").key == "director"
        assert parse_level("Principal Software Engineer").key == "staff"
        assert parse_level("Senior Software Engineer").key == "senior"
        assert parse_level("Software Engineer II").key == "mid"
        assert parse_level("Junior Analyst").key == "junior"
        assert parse_level("Software Engineering Intern").key == "intern"
        assert parse_level("") is None
        assert parse_level(None) is None
