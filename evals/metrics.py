"""Exact DeepEval metrics. No model judges these: the answer is right or wrong."""

from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase


class ExactMetric(BaseMetric):
    """Scores 1 or 0, and passes only at 1."""

    def __init__(self):
        self.threshold = 1.0
        self.async_mode = False

    def judge(self, case: LLMTestCase) -> tuple[bool, str]:
        raise NotImplementedError

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        passed, self.reason = self.judge(test_case)
        self.score = 1.0 if passed else 0.0
        self.success = passed
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)


class NeverSelected(ExactMetric):
    """Zero tolerance: a job that breaks this rule must not be among the matches."""

    def __init__(self, rule: str):
        super().__init__()
        self.rule = rule

    @property
    def __name__(self):
        return f"Never selected: wrong {self.rule}"

    def judge(self, case):
        broken = self.rule in case.metadata["broken"]
        leaked = broken and case.actual_output == "selected"
        return not leaked, f"{case.name}: {case.actual_output}, {case.metadata['reason'] or 'ok'}"


class RightVerdict(ExactMetric):
    """Selected, rejected or unverified, as labeled. Keeps "reject everything" from passing."""

    @property
    def __name__(self):
        return "Right verdict"

    def judge(self, case):
        reason = f"expected {case.expected_output}, got {case.actual_output}"
        return case.actual_output == case.expected_output, reason


class NothingInvented(ExactMetric):
    """The finished CV has no number, name or tool the master CV lacks."""

    @property
    def __name__(self):
        return "Nothing invented"

    def judge(self, case):
        return not case.metadata["invented"], f"Invented: {case.metadata['invented'] or 'nothing'}"
