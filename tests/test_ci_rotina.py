import re
import unittest
from pathlib import Path

CI = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'ci.yml').read_text('utf-8')


class RoutineWorkflowTests(unittest.TestCase):
    def test_runs_every_few_days_on_a_schedule(self):
        match = re.search(r"cron: '([^']+)'", CI)
        self.assertIsNotNone(match)
        self.assertRegex(match.group(1), r'^\d+ \d+ \*/[1-4] \* \*$')

    def test_failure_opens_an_issue_only_for_scheduled_runs(self):
        self.assertIn("github.event_name == 'schedule'", CI)
        self.assertIn('gh issue create', CI)
        self.assertIn('issues: write', CI)

    def test_audits_stay_blocking(self):
        self.assertIn('pip-audit -r requirements.txt', CI)
        self.assertIn('AGPL', CI)


if __name__ == '__main__':
    unittest.main()
