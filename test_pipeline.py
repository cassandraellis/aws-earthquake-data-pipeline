import unittest
from unittest.mock import Mock
from pipeline import replay, rows, transform
from deploy import preflight
from infrastructure import template


class Checks(unittest.TestCase):
    def test_report(self):
        report = replay()
        self.assertEqual((sum(r[1] for r in report),sum(r[3] for r in report)), (20,5))
        self.assertIn(("1960s",4,9.5,2), report)

    def test_location(self):
        item = transform(["I",*map(str,rows()[0])])
        self.assertEqual(item["region"],"Near the Coast of Ecuador")
        self.assertEqual(item["hemisphere"],"N")

    def test_reject(self):
        for index,value in [(0,"D"),(1,"bad"),(2," "),(3,"11"),(4,"91"),(5,"181")]:
            row = ["I",*map(str,rows()[0])]
            row[index] = value
            with self.assertRaises(ValueError):
                transform(row)

    def test_plan(self):
        for kind,state in [("PAID","ACTIVE"),("FREE","EXPIRED")]:
            session = Mock()
            session.client.return_value.get_account_plan_state.return_value = dict(
                accountPlanType=kind,accountPlanStatus=state)
            with self.assertRaises(RuntimeError):
                preflight(session)
            self.assertEqual(session.client.call_count,1)

    def test_contract(self):
        res = template()["Resources"]
        self.assertTrue(res["Sink"]["Properties"]["S3Settings"]["IncludeOpForFullLoad"])
        self.assertEqual(len(res["History"]["Properties"]["TableInput"]["StorageDescriptor"]["Columns"]),6)
        self.assertEqual(len(set(r[0] for r in rows())),20)
