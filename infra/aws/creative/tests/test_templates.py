"""Cost and safety rules the templates must keep. Reads files only, never AWS."""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Loader(yaml.SafeLoader):
    pass


Loader.add_multi_constructor("!", lambda loader, tag, node: {tag: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else
    loader.construct_sequence(node, deep=True) if isinstance(node, yaml.SequenceNode) else
    loader.construct_mapping(node, deep=True))})


def load(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader)


class Templates(unittest.TestCase):
    def test_gpu_is_off_and_nothing_can_start_one(self):
        t = load("gpu-worker.yaml")
        self.assertEqual(t["Parameters"]["Enabled"]["Default"], "false")
        group = t["Resources"]["GpuAsg"]["Properties"]
        self.assertEqual((group["MinSize"], group["DesiredCapacity"]), ("0", "0"))
        self.assertEqual(group["MaxSize"], {"If": ["GpuAllowed", "1", "0"]})
        policies = [r["Properties"]["ScalingAdjustment"] for r in t["Resources"].values()
                    if r["Type"] == "AWS::AutoScaling::ScalingPolicy"]
        self.assertEqual(policies, [0])

    def test_lambda_copies_are_limited(self):
        for name, logical in (("worker.yaml", "Worker"), ("director.yaml", "Director")):
            t = load(name)
            self.assertEqual(t["Resources"][logical]["Properties"]["ReservedConcurrentExecutions"], {"Ref": "MaxParallel"})
            self.assertLessEqual(t["Parameters"]["MaxParallel"]["Default"], 2)

    def test_budget_watches_this_project_only_and_can_stop_it(self):
        r = load("guardrails.yaml")["Resources"]
        budget = r["MonthlyBudget"]["Properties"]["Budget"]
        self.assertEqual(budget["CostFilters"]["TagKeyValue"], [{"Join": ["", ["user:Project$", {"Ref": "ProjectTag"}]]}])
        self.assertEqual(r["StopAtLimit"]["Properties"]["ApprovalModel"], "AUTOMATIC")
        allowed = r["BudgetRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"][0]
        self.assertIn("iam:PolicyARN", allowed["Condition"]["ArnEquals"])

    def test_no_always_on_costs_and_no_public_access(self):
        costly = {"AWS::EC2::NatGateway", "AWS::EC2::Instance", "AWS::RDS::DBInstance", "AWS::Lambda::Url", "AWS::EC2::InternetGateway"}
        for path in ROOT.glob("*.yaml"):
            self.assertFalse(costly & {r["Type"] for r in load(path.name)["Resources"].values()}, path.name)

    def test_no_account_numbers(self):
        for path in [p for p in ROOT.rglob("*") if p.suffix in {".yaml", ".py", ".md", ".json"}]:
            self.assertIsNone(re.search(r"(?<![\w.])\d{12}(?![\w.])", path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()
