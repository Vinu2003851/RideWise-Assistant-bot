"""The functions the LLM may call. A Session fixes the role and customer; the LLM cannot change them."""
from datetime import datetime, timezone

import calculators as calc
import config
import db
import retriever

NOT_FOUND = {"error": "No such record is available to you."}
TIME_COLUMNS = {"booked_at", "scheduled_start", "scheduled_end", "actual_return_at",
                "cancelled_at", "paid_at", "reported_at", "created_at"}


def ist(ts):
    if not ts:
        return ts
    utc = calc.parse(ts).replace(tzinfo=timezone.utc)
    return utc.astimezone(config.IST).strftime("%d %b %Y, %H:%M IST")


def present(row: dict) -> dict:
    return {k: ist(v) if k in TIME_COLUMNS else db.clean(v) for k, v in row.items()}


class Session:
    def __init__(self, role: str, customer_id: str | None = None):
        if role not in ("customer", "agent"):
            raise ValueError("Unknown role")
        self.role = role
        self.customer_id = None
        if role == "customer":
            found = db.rows("SELECT customer_id FROM customers WHERE customer_id = ?",
                            ((customer_id or "").strip().upper(),))
            if not found:
                raise ValueError("Customer ID not found")
            self.customer_id = found[0]["customer_id"]

    # ---- access check used by every booking tool ----
    def _booking(self, booking_id: str):
        found = db.rows(
            "SELECT b.*, v.model, v.vehicle_type, v.registration_no, v.hub_name, v.hourly_rate, "
            "v.daily_rate, c.customer_tier FROM bookings b JOIN vehicles v USING (vehicle_id) "
            "JOIN customers c USING (customer_id) WHERE b.booking_id = ?",
            (str(booking_id).strip().upper(),))
        if not found or (self.role == "customer" and found[0]["customer_id"] != self.customer_id):
            return None
        return found[0]

    def _target(self, customer_id):
        return self.customer_id if self.role == "customer" else (customer_id or "").strip().upper()

    # ---- tools ----
    def get_customer(self, customer_id: str = None):
        found = db.rows("SELECT * FROM customers WHERE customer_id = ?", (self._target(customer_id),))
        if not found:
            return NOT_FOUND
        c = found[0]
        c["driving_license_no"] = "****" + (c["driving_license_no"] or "")[-4:]
        c.pop("date_of_birth")
        c["created_at"] = ist(c["created_at"])
        return c

    def find_customer(self, query: str):
        if len(query.strip()) < 3:
            return {"error": "Give at least 3 characters."}
        like = f"%{query.strip()}%"
        return db.rows("SELECT customer_id, full_name, phone, email, customer_tier, kyc_status FROM customers "
                       "WHERE customer_id LIKE ? OR full_name LIKE ? OR phone LIKE ? OR email LIKE ? LIMIT 5",
                       (like,) * 4)

    def list_bookings(self, customer_id: str = None, status: str = None):
        sql = ("SELECT b.booking_id, b.booking_status, b.booked_at, b.scheduled_start, b.scheduled_end, "
               "v.model, v.hub_name FROM bookings b JOIN vehicles v USING (vehicle_id) WHERE b.customer_id = ?")
        params = [self._target(customer_id)]
        if status:
            sql += " AND b.booking_status = ?"
            params.append(status.upper())
        found = db.rows(sql + " ORDER BY b.scheduled_start DESC", params)
        return {"total": len(found), "latest": [present(r) for r in found[:20]]}

    def get_booking(self, booking_id: str):
        b = self._booking(booking_id)
        if not b:
            return NOT_FOUND
        payments = db.rows("SELECT * FROM payments WHERE booking_id = ? ORDER BY paid_at", (b["booking_id"],))
        damage = db.rows("SELECT * FROM damage_reports WHERE booking_id = ?", (b["booking_id"],))
        if self.role == "customer":  # staff notes are internal
            for p in payments:
                p.pop("remarks")
        return {"booking": present(b), "payments": [present(p) for p in payments],
                "damage_reports": [present(d) for d in damage]}

    def calculate_refund(self, booking_id: str, cancel_time_ist: str = None):
        b = self._booking(booking_id)
        if not b:
            return NOT_FOUND
        status = b["booking_status"]
        paid = db.rows("SELECT * FROM payments WHERE booking_id = ?", (b["booking_id"],))

        def total(kind, state, column):
            return round(sum(p[column] for p in paid
                             if p["payment_type"] == kind and p["payment_status"] == state), 2)

        notes, hours = [], None
        if status in ("CMP", "ONG"):
            return {"eligible": False, "reason": f"Booking is {status}; it can no longer be cancelled."}
        if status == "CNL_S":
            pct, version = 100, "Cancelled by RideWise: 100% under either version"
        elif status == "NSH":
            pct, version = 0, "No-show: no refund (RW-POL-01 7.2)"
        else:
            if status == "CNL_U":
                if not b["cancelled_at"]:
                    return {"error": "Cancellation time is missing; escalate to support."}
                cancel = calc.parse(b["cancelled_at"])
            elif cancel_time_ist:
                local = datetime.strptime(cancel_time_ist, "%Y-%m-%d %H:%M").replace(tzinfo=config.IST)
                cancel = local.astimezone(timezone.utc).replace(tzinfo=None)
                notes.append("Hypothetical cancellation time.")
            else:
                cancel = config.now_utc()
                notes.append("Estimate assuming cancellation now: " + ist(cancel.strftime(calc.FMT)))
            hours = (calc.parse(b["scheduled_start"]) - cancel).total_seconds() / 3600
            if hours <= 0:
                return {"eligible": False, "reason": "Scheduled pickup time has passed, so it cannot be cancelled."}
            pct, version = calc.refund_percent(b["booked_at"], hours)

        charge, gst = total("BOOKING", "SUCCESS", "amount"), total("BOOKING", "SUCCESS", "gst_amount")
        if total("BOOKING", "PENDING", "amount"):
            notes.append("A pending payment is not counted until it succeeds.")
        refund, refund_gst = round(charge * pct / 100, 2), round(gst * pct / 100, 2)
        recorded = round(-(total("REFUND", "SUCCESS", "amount") + total("REFUND", "SUCCESS", "gst_amount")), 2)
        result = {
            "policy": version, "booked_at": ist(b["booked_at"]), "pickup": ist(b["scheduled_start"]),
            "hours_before_pickup": None if hours is None else round(hours, 2), "refund_percent": pct,
            "rental_charge_paid": charge, "refund": refund, "gst_refund": refund_gst,
            "total_refund": round(refund + refund_gst, 2), "refund_recorded_in_system": recorded, "notes": notes,
            "deposit_note": "Any deposit is returned in full; deposit returns are not recorded in this system.",
        }
        if status.startswith("CNL") and abs(recorded - result["total_refund"]) > 1:
            notes.append("MISMATCH between the policy amount and the recorded refund.")
        return result

    def calculate_charges(self, booking_id: str, minutes_late: float = None, battery_pct: int = None):
        b = self._booking(booking_id)
        if not b:
            return NOT_FOUND
        notes = []
        hypothetical = minutes_late is not None or battery_pct is not None
        end = calc.parse(b["scheduled_end"])
        if minutes_late is None:
            if b["actual_return_at"]:
                minutes_late = (calc.parse(b["actual_return_at"]) - end).total_seconds() / 60
            else:
                minutes_late = 0
                notes.append("No return time recorded, so no actual late fee can be calculated.")
                if b["booking_status"] == "ONG" and config.now_utc() > end:
                    notes.append("The rental is past its scheduled return time.")
        late = calc.late_fee(minutes_late, b["hourly_rate"], b["customer_tier"])
        battery = calc.battery_fee(b["vehicle_type"], b["return_battery_pct"] if battery_pct is None else battery_pct)
        damage = db.rows("SELECT report_id, damage_category, assessed_cost, claim_status FROM damage_reports "
                         "WHERE booking_id = ?", (b["booking_id"],))
        for d in damage:
            d.update(calc.with_gst(d["assessed_cost"] or 0 if d["claim_status"] == "CHARGED" else 0))
        expected = round(late["total"] + battery["total"] + sum(d["total"] for d in damage), 2)
        recorded = db.rows("SELECT payment_status, ROUND(SUM(amount + gst_amount), 2) AS total FROM payments "
                           "WHERE booking_id = ? AND payment_type = 'PENALTY' GROUP BY payment_status",
                           (b["booking_id"],))
        recorded = {r["payment_status"]: r["total"] for r in recorded}
        if hypothetical:
            notes.append("Hypothetical estimate.")
        elif abs(recorded.get("SUCCESS", 0) + recorded.get("PENDING", 0) - expected) > 1:
            notes.append("MISMATCH between charges under policy and penalty payments recorded.")
        return {"scheduled_return": ist(b["scheduled_end"]), "actual_return": ist(b["actual_return_at"]),
                "tier": b["customer_tier"], "hourly_rate": b["hourly_rate"], "late_fee": late,
                "low_battery_fee": battery, "damage": damage, "total_due_under_policy": expected,
                "penalty_payments_recorded": recorded, "notes": notes}

    def quote_rental(self, model: str, hours: float):
        found = db.rows("SELECT DISTINCT model, hourly_rate, daily_rate FROM vehicles "
                        "WHERE model LIKE ? AND status = 'ACTIVE'", (f"%{model}%",))
        if not found:
            return {"error": "No active model matches that name."}
        return [{**v, **calc.rental_charge(hours, v["hourly_rate"], v["daily_rate"])} for v in found]

    def what_if_refund(self, rental_charge: float, hours_before_pickup: float, booking_date_ist: str):
        local = datetime.strptime(booking_date_ist, "%Y-%m-%d").replace(hour=12, tzinfo=config.IST)
        booked = local.astimezone(timezone.utc).strftime(calc.FMT)
        pct, version = calc.refund_percent(booked, hours_before_pickup)
        return {"policy": version, "refund_percent": pct, **calc.with_gst(rental_charge * pct / 100)}

    def list_vehicle_models(self, hub: str = None):
        return db.rows("SELECT DISTINCT model, vehicle_type, hub_name, hourly_rate, daily_rate FROM vehicles "
                       "WHERE status = 'ACTIVE' AND hub_name LIKE ? ORDER BY hub_name, model", (f"%{hub or ''}%",))

    def run_sql(self, query: str):
        if self.role != "agent":
            return NOT_FOUND
        return db.safe_query(query)

    def search_policy(self, query: str):
        try:
            return retriever.search(query)
        except Exception:  # embeddings unavailable: return all policy text rather than nothing
            return retriever.load_chunks()

    # ---- what the LLM is told ----
    def schemas(self) -> list:
        agent = self.role == "agent"
        text, number = {"type": "string"}, {"type": "number"}

        def tool(name, description, props=None, required=()):
            return {"type": "function", "function": {
                "name": name, "description": description,
                "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}

        who = {"customer_id": text} if agent else {}
        need = ["customer_id"] if agent else []
        tools = [
            tool("get_customer", "Customer profile: tier, KYC status, contact details.", who, need),
            tool("list_bookings", "Bookings, newest first. status: UPC, ONG, CMP, CNL_U, CNL_S, NSH.",
                 {**who, "status": text}, need),
            tool("get_booking", "One booking with its payments and damage reports.",
                 {"booking_id": text}, ["booking_id"]),
            tool("calculate_refund", "Refund for a cancelled or upcoming booking. Omit cancel_time_ist for "
                 "'if I cancel now'. Format YYYY-MM-DD HH:MM.",
                 {"booking_id": text, "cancel_time_ist": text}, ["booking_id"]),
            tool("calculate_charges", "Late, battery and damage charges for a booking. Pass minutes_late or "
                 "battery_pct only for hypothetical questions.",
                 {"booking_id": text, "minutes_late": number, "battery_pct": {"type": "integer"}}, ["booking_id"]),
            tool("quote_rental", "Rental price for a vehicle model and duration in hours.",
                 {"model": text, "hours": number}, ["model", "hours"]),
            tool("what_if_refund", "Refund for a hypothetical cancellation with no booking ID. "
                 "booking_date_ist is YYYY-MM-DD.",
                 {"rental_charge": number, "hours_before_pickup": number, "booking_date_ist": text},
                 ["rental_charge", "hours_before_pickup", "booking_date_ist"]),
            tool("search_policy", "Search RideWise policy documents: rental terms, KYC, cancellation, "
                 "penalties, EV use.", {"query": text}, ["query"]),
            tool("list_vehicle_models", "Models, hubs and rates offered to customers.", {"hub": text}),
        ]
        if agent:
            tools += [
                tool("find_customer", "Find a customer by ID, name, phone or email.", {"query": text}, ["query"]),
                tool("run_sql", "Read-only SQLite SELECT for operational questions. Tables: customers(customer_id, "
                     "full_name, city, kyc_status, customer_tier, created_at), vehicles(vehicle_id, registration_no, "
                     "vehicle_type, model, hub_name, hourly_rate, daily_rate, battery_capacity_kwh, status, "
                     "commissioned_on), bookings(booking_id, customer_id, vehicle_id, booked_at, scheduled_start, "
                     "scheduled_end, actual_return_at, cancelled_at, booking_status, return_battery_pct), "
                     "payments(payment_id, booking_id, payment_type BOOKING/DEPOSIT/PENALTY/REFUND, amount excl GST, "
                     "gst_amount, payment_method, payment_status SUCCESS/FAILED/PENDING, transaction_ref, paid_at, "
                     "remarks), damage_reports(report_id, booking_id, vehicle_id, reported_by, damage_category, "
                     "severity, description, assessed_cost, claim_status, reported_at). Times are UTC; use "
                     "datetime(col,'+330 minutes') for IST. City is spelled Bengaluru, Bangalore or BLR.",
                     {"query": text}, ["query"]),
            ]
        return tools

    def call(self, name: str, args: dict):
        if name not in {t["function"]["name"] for t in self.schemas()}:
            return {"error": "That tool is not available."}
        try:
            return getattr(self, name)(**args)
        except Exception as exc:  # report bad arguments or SQL back to the model
            return {"error": f"{type(exc).__name__}: {exc}"}
