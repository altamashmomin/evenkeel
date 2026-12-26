"""Bills with an exact due date (migration #023): one-time bills, recurring
bills that start on a date, and the Home "Coming up" list they appear in.

The rule under test everywhere: a bill is due in month P when it has no start
month (every bill made before #023), or it starts in P, or it repeats and
started earlier. An unpaid one-time bill keeps showing until paid or deleted."""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import _seedbase

import actions
import derivations

NOV, DEC, JAN, FEB = "2026-11", "2026-12", "2027-01", "2027-02"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ledger-bill-schedule-")
        self.db_path = Path(self.tmp.name) / "test.db"
        _seedbase.seed_into(self.db_path, seed=61, months=1)
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def add(self, name, due_date, one_time=False, amount="40.00", **extra):
        return actions.create_bill(self.db, "ui:avery", {
            "name": name, "amount": amount, "due_date": due_date,
            "one_time": one_time, **extra})

    def upcoming(self, period):
        return {b["name"]: b for b in derivations.upcoming_bills(self.db, period)}

    def forecast_names(self, period, current=None):
        return [b["name"] for b in derivations.cash_flow_forecast(
            self.db, period, current or period)["bills_remaining"]]

    def pay(self, bill, **data):
        return actions.mark_bill_paid(self.db, "ui:avery", bill["id"], data, 1)


class CreateTests(Base):
    def test_one_time_stores_its_month_and_day(self):
        b = self.add("Car repair", "2026-12-30", one_time=True)
        self.assertEqual((30, DEC, 1), (b["due_day"], b["start_period"], b["one_time"]))
        audit = self.db.execute("SELECT detail_json FROM audit_log WHERE action = "
                                "'create_bill' ORDER BY id DESC").fetchone()
        self.assertEqual(DEC, json.loads(audit["detail_json"])["bill"]["start_period"])

    def test_recurring_with_a_date_starts_that_month(self):
        b = self.add("Gym", "2027-01-15")
        self.assertEqual((15, JAN, 0), (b["due_day"], b["start_period"], b["one_time"]))

    def test_due_day_only_still_means_every_month(self):
        b = actions.create_bill(self.db, "ui:avery",
                                {"name": "Gym", "amount": 30, "due_day": 10})
        self.assertEqual((10, None, 0), (b["due_day"], b["start_period"], b["one_time"]))

    def test_bad_input_writes_nothing(self):
        before = self.db.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        for data, msg in (
                ({"due_date": "2026-02-30"}, "due date"),
                ({"due_date": 20261230}, "due date"),
                ({"due_day": 5, "one_time": True}, "one-time bill needs a due date"),
                ({"due_date": "2026-12-30", "one_time": "no"}, "one_time")):
            with self.assertRaisesRegex(ValueError, msg):
                actions.create_bill(self.db, "ui:avery",
                                    {"name": "X", "amount": 5, **data})
        self.assertEqual(before, self.db.execute(
            "SELECT COUNT(*) FROM bills").fetchone()[0])


class DuplicateTests(Base):
    def test_refuses_a_second_copy_of_a_recurring_bill(self):
        for one_time in (False, True):
            with self.assertRaisesRegex(actions.ActionError, "already have"):
                self.add("  internet ", "2026-12-18", one_time=one_time)

    def test_due_day_only_payload_stays_frozen(self):
        actions.create_bill(self.db, "ui:avery",
                            {"name": "Rent", "amount": 1850, "due_day": 1})

    def test_same_one_time_bill_twice_refused_but_another_date_is_fine(self):
        self.add("Car repair", "2026-12-23", one_time=True)
        with self.assertRaisesRegex(actions.ActionError, "already have"):
            self.add("Car repair", "2026-12-23", one_time=True)
        self.add("Car repair", "2026-12-29", one_time=True)

    def test_recurring_over_a_one_time_in_a_covered_month_refused(self):
        self.add("Storage", "2027-01-05", one_time=True)
        with self.assertRaisesRegex(actions.ActionError, "already have"):
            self.add("Storage", "2026-12-05")
        self.add("Storage", "2027-02-05")

    def test_one_time_before_a_recurring_bill_starts_is_fine(self):
        self.add("Storage", "2027-02-05")
        self.add("Storage", "2027-01-05", one_time=True)

    def test_deleted_bill_does_not_block_the_name(self):
        b = self.add("Gym", "2026-12-05")
        actions.delete_bill(self.db, "ui:avery", b["id"])
        self.add("Gym", "2026-12-05")


class ScheduleTests(Base):
    def test_one_time_is_due_only_in_its_month_and_carries_until_paid(self):
        b = self.add("Car repair", "2026-12-23", one_time=True)
        self.assertEqual("2026-12-23", self.upcoming(DEC)["Car repair"]["due_date"])
        # Still owed after the month turns: neither list may silently drop it.
        self.assertEqual("2026-12-23", self.upcoming(JAN)["Car repair"]["due_date"])
        self.assertIn("Car repair", self.forecast_names(DEC))
        self.assertIn("Car repair", self.forecast_names(JAN))
        self.assertNotIn("Car repair", self.forecast_names(NOV))
        # Browsing ahead in December must not count it a second time in January.
        self.assertNotIn("Car repair", self.forecast_names(JAN, current=DEC))
        self.pay(b)
        for p in (NOV, DEC, JAN):
            self.assertNotIn("Car repair", self.upcoming(p))
            self.assertNotIn("Car repair", self.forecast_names(p))

    def test_future_recurring_is_listed_but_not_owed_before_it_starts(self):
        self.add("Gym", "2027-01-15")
        self.assertEqual("2027-01-15", self.upcoming(DEC)["Gym"]["due_date"])
        self.assertNotIn("Gym", self.forecast_names(DEC))
        self.assertIn("Gym", self.forecast_names(JAN))
        self.assertIn("Gym", self.forecast_names(FEB))
        self.assertEqual("2027-02-15", self.upcoming(FEB)["Gym"]["due_date"])

    def test_forecast_total_counts_each_bill_once(self):
        base = derivations.cash_flow_forecast(self.db, DEC)["bills_remaining_cents"]
        self.add("Car repair", "2026-12-23", one_time=True, amount="100.00")
        self.add("Gym", "2026-12-28", amount="30.00")
        after = derivations.cash_flow_forecast(self.db, DEC)
        self.assertEqual(base + 13000, after["bills_remaining_cents"])
        names = [b["name"] for b in after["bills_remaining"]]
        self.assertEqual(len(names), len(set(names)))

    def test_upcoming_is_sorted_by_real_due_date(self):
        self.add("Later", "2027-01-02", one_time=True)
        self.add("Old", "2026-11-29", one_time=True)
        self.add("Soon", "2026-12-20")
        rows = derivations.upcoming_bills(self.db, DEC)
        dates = [r["due_date"] for r in rows]
        self.assertEqual(sorted(dates), dates)
        self.assertEqual(("Old", "Later"), (rows[0]["name"], rows[-1]["name"]))

    def test_payment_lands_on_the_bills_own_month(self):
        b = self.add("Car repair", "2026-12-23", one_time=True)
        _, period = self.pay(b)
        self.assertEqual(DEC, period)
        # Undo with whatever month the caller defaulted to.
        actions.unmark_bill_paid(self.db, "ui:avery", b["id"], JAN)
        self.assertIn("Car repair", self.upcoming(DEC))

    def test_paying_a_month_the_bill_is_not_due_in_is_refused(self):
        once = self.add("Car repair", "2026-12-23", one_time=True)
        gym = self.add("Gym", "2027-01-15")
        for bill, period in ((once, JAN), (gym, DEC)):
            with self.assertRaisesRegex(actions.ActionError, "isn't due"):
                self.pay(bill, period=period)
        self.assertEqual(0, self.db.execute(
            "SELECT COUNT(*) FROM bill_payments WHERE bill_id IN (?, ?)",
            (once["id"], gym["id"])).fetchone()[0])

    def test_feed_and_check_ins_follow_the_schedule(self):
        self.add("Car repair", "2026-12-23", one_time=True)
        self.add("Gym", "2027-01-15")
        ev = [(e["name"], e["date"]) for e in
              derivations.calendar_events(self.db, "2026-12-26")
              if e["name"] in ("Car repair", "Gym")]
        self.assertEqual([("Car repair", "2026-12-23"), ("Gym", "2027-01-15"),
                          ("Gym", "2027-02-15")], ev)

        def due(as_of):
            return {(c["name"], c["due_date"], c["level"]) for c in
                    derivations.check_ins(self.db, as_of) if c["kind"] == "bill_due"}
        self.assertIn(("Car repair", "2026-12-23", "overdue"), due("2026-12-26"))
        self.assertIn(("Car repair", "2026-12-23", "overdue"), due("2027-01-04"))
        self.assertFalse([c for c in due("2026-12-26") if c[0] == "Gym"])


class UpdateTests(Base):
    def test_one_time_can_move_and_a_paid_one_cannot_leave_its_month(self):
        b = self.add("Car repair", "2026-12-23", one_time=True)
        moved = actions.update_bill(self.db, "ui:avery", b["id"],
                                    {"due_date": "2027-01-04"})
        self.assertEqual((4, JAN, 1),
                         (moved["due_day"], moved["start_period"], moved["one_time"]))
        self.pay(b)
        with self.assertRaisesRegex(actions.ActionError, "undo"):
            actions.update_bill(self.db, "ui:avery", b["id"], {"due_date": "2027-02-04"})
        same = actions.update_bill(self.db, "ui:avery", b["id"],
                                   {"due_date": "2027-01-06"})
        self.assertEqual(6, same["due_day"])

    def test_ordinary_edit_leaves_the_schedule_alone(self):
        b = self.add("Gym", "2027-01-15")
        e = actions.update_bill(self.db, "ui:avery", b["id"], {"amount": 50, "due_day": 20})
        self.assertEqual((20, JAN, 0), (e["due_day"], e["start_period"], e["one_time"]))


class RouteTests(Base):
    def setUp(self):
        super().setUp()
        self.env = {k: os.environ.get(k) for k in ("DATABASE_PATH", "SECRET_KEY")}
        os.environ["DATABASE_PATH"] = str(self.db_path)
        os.environ["SECRET_KEY"] = "bill-schedule-test"
        spec = importlib.util.spec_from_file_location("app_bill_schedule", REPO / "app.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.module.app.config["TESTING"] = True
        self.module.current_period = lambda: DEC
        self.client = self.module.app.test_client()
        with self.client.session_transaction() as s:
            s["user_id"] = 1

    def tearDown(self):
        for k, v in self.env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        super().tearDown()

    def post(self, **body):
        return self.client.post("/api/bills", json=body)

    def table(self, name):
        return [tuple(r) for r in self.db.execute(f"SELECT * FROM {name} ORDER BY id")]

    def test_three_adds_persist_sort_and_leave_saved_records_alone(self):
        tables = ("bills", "bill_payments", "transactions", "goals")
        before = {t: self.table(t) for t in tables}
        balance = self.client.get("/api/balance").get_json()
        shown = {b["id"] for b in self.client.get("/api/bills/upcoming").get_json()}
        for body in ({"name": "Car repair", "due_date": "2026-12-30", "one_time": True},
                     {"name": "Gym", "due_date": "2027-01-15", "one_time": False},
                     {"name": "Dentist", "due_date": "2026-12-23", "one_time": True}):
            self.assertEqual(201, self.post(amount="40.00", **body).status_code)
        for _ in range(2):            # a refresh reads the same rows
            rows = self.client.get("/api/bills/upcoming").get_json()
            got = {r["name"]: (r["due_date"], r["one_time"], r["period"]) for r in rows}
            self.assertEqual(("2026-12-30", True, DEC), got["Car repair"])
            self.assertEqual(("2027-01-15", False, JAN), got["Gym"])
            self.assertEqual(("2026-12-23", True, DEC), got["Dentist"])
            self.assertEqual(sorted(r["due_date"] for r in rows),
                             [r["due_date"] for r in rows])
        self.assertEqual(shown, {r["id"] for r in rows} & shown)
        self.assertEqual(before["bills"], self.table("bills")[:len(before["bills"])])
        for t in tables[1:]:
            self.assertEqual(before[t], self.table(t))
        self.assertEqual(balance, self.client.get("/api/balance").get_json())

    def test_every_month_scoped_surface_agrees(self):
        self.post(name="Car repair", amount=40, due_date="2026-12-23", one_time=True)
        self.post(name="Gym", amount=40, due_date="2027-01-15")

        def seen(period):
            c = self.client
            return [{r["name"] for r in rows} & {"Car repair", "Gym"} for rows in (
                c.get(f"/api/bills?period={period}").get_json(),
                c.get(f"/api/dashboard?month={period}").get_json()["unpaid_bills"],
                c.get(f"/api/household_snapshot?month={period}").get_json()["bills"],
                c.get(f"/api/analytics/bill-variance?period={period}").get_json()["bills"])]
        self.assertEqual([{"Car repair"}] * 4, seen(DEC))
        self.assertEqual([{"Gym"}] * 4, seen(JAN))

    def test_forecast_route_carries_only_into_the_current_month(self):
        self.post(name="Old", amount=40, due_date="2026-11-23", one_time=True)

        def names(period):
            r = self.client.get(f"/api/analytics/cash-flow-forecast?period={period}")
            return [b["name"] for b in r.get_json()["bills_remaining"]]
        self.assertEqual([1, 1, 0], [names(p).count("Old") for p in (NOV, DEC, JAN)])
        self.assertEqual(400, self.client.get(
            "/api/analytics/cash-flow-forecast?period=nope").status_code)

    def test_recurring_rows_keep_the_frozen_shape(self):
        for r in self.client.get("/api/bills").get_json():
            self.assertEqual({"id", "name", "amount", "due_day", "category",
                              "paid_this_period", "paid_on", "period"}, set(r))

    def test_duplicate_is_a_clean_400(self):
        res = self.post(name="Rent", amount=1850, due_date="2026-12-01")
        self.assertEqual(400, res.status_code)
        self.assertIn("already have", res.get_json()["error"])

    def test_upcoming_needs_a_session_and_a_real_month(self):
        self.assertEqual(401, self.module.app.test_client()
                         .get("/api/bills/upcoming").status_code)
        for bad in ("nope", "2026-13", "2026-1x"):
            self.assertEqual(400, self.client.get(
                f"/api/bills/upcoming?period={bad}").status_code)


if __name__ == "__main__":
    unittest.main()
