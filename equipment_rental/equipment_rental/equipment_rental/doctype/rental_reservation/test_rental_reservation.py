# Copyright (c) 2026, Kendal and Contributors
# See license.txt

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

from equipment_rental import project_tasks, rental_hooks


# On IntegrationTestCase, the doctype test records and all
# link-field test record dependencies are recursively loaded
# Use these module variables to add/remove to/from that list
EXTRA_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]
IGNORE_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]



class IntegrationTestRentalReservation(IntegrationTestCase):
	"""
	Integration tests for RentalReservation.
	Use this class for testing interactions between multiple components.
	"""

	def test_defaults_site_install_for_new_reservation_with_required_item(self):
		doc = SimpleNamespace(items=[SimpleNamespace(item_code="INSTALLABLE")], include_site_install=0)
		doc.is_new = Mock(return_value=True)

		with patch.object(frappe.db, "get_value", return_value=1):
			rental_hooks.default_include_site_install(doc)

		self.assertEqual(doc.include_site_install, 1)

	def test_install_task_is_gated_and_uses_quantity_weighted_minutes(self):
		load_out = datetime(2026, 12, 30, 10, 0)
		doc = self._reservation_for_task_generation(load_out, include_site_install=1)
		tasks = self._generate_tasks(doc)
		subjects = [task.subject for task in tasks]

		install_index = next(i for i, subject in enumerate(subjects) if subject.startswith("[INSTALL]"))
		last_delivery_index = max(i for i, subject in enumerate(subjects) if subject.startswith("[DELIVERY"))
		first_pickup_index = next(i for i, subject in enumerate(subjects) if subject.startswith("[PICKUP"))
		install = tasks[install_index]
		self.assertEqual(install_index, last_delivery_index + 1)
		self.assertEqual(first_pickup_index, install_index + 1)
		self.assertEqual(install.expected_time, 1.0)
		self.assertEqual(install.scheduled_start_dt, load_out + timedelta(minutes=30))
		self.assertEqual(install.scheduled_end_dt, load_out + timedelta(hours=1, minutes=30))

		doc.include_site_install = 0
		tasks = self._generate_tasks(doc)
		self.assertFalse(any(task.subject.startswith("[INSTALL]") for task in tasks))

	def test_recovery_minutes_extend_pickup_without_separate_recovery_task(self):
		doc = self._reservation_for_task_generation(datetime(2026, 12, 30, 10, 0), include_site_install=1)
		tasks = self._generate_tasks(doc)
		pickups = [task for task in tasks if task.subject.startswith("[PICKUP")]

		self.assertEqual(pickups[0].expected_time, 1.5)
		self.assertEqual(pickups[1].expected_time, 1.0)
		self.assertEqual(sum(task.expected_time for task in pickups), 2.5)
		self.assertEqual(pickups[0].scheduled_end_dt, doc.show_end_datetime + timedelta(hours=1.5))
		self.assertFalse(any(task.subject.startswith("[RECOVERY]") for task in tasks))

	def test_schedule_sync_uses_delivery_midpoint_and_pickup_start(self):
		for subject, start, duration, field, expected in (
			("[DELIVERY 1/2] RES-2026-00001", datetime(2026, 12, 30, 7, 30), 3, "load_out_datetime", datetime(2026, 12, 30, 9, 0)),
			("[PICKUP 1/2] RES-2026-00001", datetime(2026, 12, 31, 10, 0), 1.5, "show_end_datetime", datetime(2026, 12, 31, 10, 0)),
		):
			with self.subTest(subject=subject):
				reservation = Mock(project=None)
				reservation.get.return_value = None
				doc = frappe._dict(
					rental_reservation="RES-2026-00001",
					subject=subject,
					scheduled_start_dt=start,
					scheduled_end_dt=start + timedelta(hours=duration),
					expected_time=duration,
				)
				frappe.flags.in_rental_sync = False
				with (
					patch.object(frappe.db, "exists", return_value=True),
					patch.object(frappe, "get_doc", return_value=reservation),
					patch.object(frappe, "get_all", return_value=[]),
				):
					project_tasks.sync_task_to_rental_reservation(doc)

				reservation.set.assert_called_once_with(field, expected)
				reservation.save.assert_called_once_with(ignore_permissions=True)

	@staticmethod
	def _reservation_for_task_generation(load_out, include_site_install):
		return SimpleNamespace(
			name="RES-2026-00001",
			docstatus=1,
			status="Confirmed",
			customer="CUSTOMER",
			sales_order=None,
			items=[SimpleNamespace(item_code="INSTALLABLE", qty=2)],
			include_site_install=include_site_install,
			fulfillment_type="Delivery & Pickup",
			load_out_datetime=load_out,
			show_end_datetime=load_out + timedelta(days=1),
			delivery_round_trip_hrs=1,
			pickup_round_trip_hrs=1,
			project=None,
		)

	@staticmethod
	def _generate_tasks(doc):
		created = []
		settings = frappe._dict(
			prep_ready_buffer_hours=2,
			workshop_open_time="07:30:00",
			workshop_close_time="16:00:00",
		)

		def get_value(doctype, name, fieldname, **kwargs):
			return frappe._dict(
				prep_mins_per_unit=0,
				install_mins=30,
				recovery_mins=15,
				checkin_mins_per_unit=0,
			)

		def get_doc(task):
			result = frappe._dict(task)
			result.name = f"TASK-{len(created)}" if task["doctype"] == "Task" else "PROJECT"
			result.insert = Mock()
			created.append(result)
			return result

		with (
			patch.object(frappe.defaults, "get_user_default", return_value="COMPANY"),
			patch.object(frappe, "get_single", return_value=settings),
			patch.object(frappe, "get_doc", side_effect=get_doc),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "exists", side_effect=lambda doctype, name: doctype == "DocType"),
			patch.object(frappe.db, "get_single_value", return_value="COMPANY"),
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(frappe.db, "set_value"),
		):
			project_tasks.ensure_rental_project_and_tasks(doc)

		return created[1:]
