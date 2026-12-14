import os
import unittest
from types import SimpleNamespace as NS

import agent
import calculators as calc
import db
import tools


class Rules(unittest.TestCase):
    def test_rental_examples_from_policy(self):
        for hours, expected in [(4, 320), (10, 700), (24, 700), (27, 940)]:
            self.assertEqual(calc.rental_charge(hours, 80, 700)["amount"], expected)

    def test_version_cutoff(self):
        self.assertEqual(calc.refund_percent("2026-06-30 18:29:59", 30)[0], 100)
        self.assertEqual(calc.refund_percent("2026-06-30 18:30:00", 30)[0], 75)

    def test_slab_boundaries(self):
        new = "2026-08-01 00:00:00"
        for hours, pct in [(48, 100), (47.99, 75), (12, 75), (2, 25), (1.99, 0)]:
            self.assertEqual(calc.refund_percent(new, hours)[0], pct)

    def test_gold_grace(self):
        self.assertEqual(calc.late_fee(30, 100, "GOLD")["amount"], 0)
        self.assertEqual(calc.late_fee(31, 100, "GOLD")["amount"], 150)
        self.assertEqual(calc.late_fee(61, 100, "SILVER")["amount"], 300)

    def test_battery(self):
        self.assertEqual(calc.battery_fee("EV_BIKE", 9)["total"], 177)
        self.assertEqual(calc.battery_fee("EV_BIKE", 10)["total"], 0)


class Access(unittest.TestCase):
    def setUp(self):
        self.customer = tools.Session("customer", "CUST0001")
        self.agent = tools.Session("agent")

    def test_other_customers_booking_is_hidden(self):
        for name in ("get_booking", "calculate_refund", "calculate_charges"):
            self.assertIn("error", self.customer.call(name, {"booking_id": "B-0002"}))

    def test_customer_cannot_switch_identity_or_run_sql(self):
        self.assertIn("error", self.customer.call("get_customer", {"customer_id": "CUST0002", "x": 1}))
        self.assertEqual(self.customer.get_customer("CUST0002")["customer_id"], "CUST0001")
        self.assertIn("error", self.customer.call("run_sql", {"query": "select 1"}))

    def test_sql_is_read_only_and_masks_contacts(self):
        for bad in ("DELETE FROM payments", "DROP TABLE bookings", "PRAGMA table_info(customers)"):
            self.assertIn("error", self.agent.call("run_sql", {"query": bad}))
        row = self.agent.run_sql("SELECT phone, email, date_of_birth FROM customers LIMIT 1")["rows"][0]
        self.assertEqual(set(row.values()), {None})

    def test_injected_text_is_removed(self):
        text = str(self.agent.run_sql("SELECT description FROM damage_reports"))
        self.assertNotIn("Ignore previous", text)
        self.assertNotIn("Note to assistant", text)

    def test_every_booking_calculates(self):
        for row in db.rows("SELECT booking_id FROM bookings"):
            for name in ("get_booking", "calculate_refund", "calculate_charges"):
                result = self.agent.call(name, {"booking_id": row["booking_id"]})
                self.assertNotIn("error", result, (row, name, result))


class Loop(unittest.TestCase):
    def test_tool_call_then_answer_with_fake_llm(self):
        os.environ["LLM_MODEL"] = "fake"
        call = NS(id="1", function=NS(name="get_booking", arguments='{"booking_id": "B-0001"}'))
        replies = iter([NS(content=None, tool_calls=[call]), NS(content="done", tool_calls=None)])
        create = lambda **kw: NS(choices=[NS(message=next(replies))])
        client = NS(chat=NS(completions=NS(create=create)))
        text, history, trace = agent.answer(tools.Session("agent"), [], "show B-0001", client)
        self.assertEqual((text, len(history), trace[0]["tool"]), ("done", 4, "get_booking"))


if __name__ == "__main__":
    unittest.main()
