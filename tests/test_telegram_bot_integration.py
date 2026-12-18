from unittest.mock import patch, MagicMock
from django.test import TestCase
from django.conf import settings

from apps.schools.models import School
from apps.accounts.models import User, UserRole
from apps.parents.models import ParentProfile, GuardianRelationship
from apps.students.models import StudentProfile, StudentStatus
from apps.teachers.models import TeacherProfile
from apps.communication.models import TelegramAccountLink
from apps.notifications.telegram_bot import TelegramBotHandler, normalize_phone, clean_telegram_caption


class TelegramBotIntegrationTests(TestCase):
    """
    Comprehensive test suite for Telegram Bot onboarding, matching, and multi-role linking.
    """

    def setUp(self):
        self.school = School.objects.create(
            name="Seattle Academy",
            code="SEA",
            calendar_preference="ETHIOPIAN"
        )

        # 1. Create Parent & Student
        self.parent_user = User.objects.create_user(
            username="parent_mohammed",
            phone="+251920138697",
            role=UserRole.PARENT,
            school=self.school,
            first_name="Mohammed",
            last_name="Jemal"
        )
        self.parent_profile = ParentProfile.objects.create(
            user=self.parent_user,
            school=self.school,
            phone="+251920138697",
            relationship="Father"
        )

        self.student_user = User.objects.create_user(
            username="stu_hanan",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Hanan",
            last_name="Mohammed"
        )
        self.student_profile = StudentProfile.objects.create(
            user=self.student_user,
            school=self.school,
            student_id="STU-SEA-9A02",
            first_name="Hanan",
            middle_name="Mohammed",
            last_name="Jemal",
            gender="F",
            phone="0911556677",
            emergency_contact="0920138697",
            status=StudentStatus.ACTIVE
        )
        GuardianRelationship.objects.create(
            school=self.school,
            parent=self.parent_profile,
            student=self.student_profile,
            is_primary=True
        )

        # 2. Create Standalone Student (no parent profile attached)
        self.standalone_student_user = User.objects.create_user(
            username="stu_solo",
            role=UserRole.STUDENT,
            school=self.school,
            first_name="Kidus",
            last_name="Tesfaye"
        )
        self.standalone_student = StudentProfile.objects.create(
            user=self.standalone_student_user,
            school=self.school,
            student_id="STU-SEA-10B01",
            first_name="Kidus",
            middle_name="Tesfaye",
            last_name="Bekele",
            gender="M",
            phone="0933445566",
            status=StudentStatus.ACTIVE
        )

        # 3. Create Teacher
        self.teacher_user = User.objects.create_user(
            username="teacher_almaz",
            role=UserRole.TEACHER,
            school=self.school,
            first_name="Almaz",
            last_name="Kebede",
            phone="0944556677"
        )
        self.teacher_profile = TeacherProfile.objects.create(
            user=self.teacher_user,
            school=self.school,
            employee_id="EMP-SEA-042",
            department="Mathematics",
            phone="0944556677"
        )

    def test_normalize_phone(self):
        """Tests that phone variations correctly identify Ethiopian formats."""
        res = normalize_phone("+251920138697")
        self.assertIn("0920138697", res)
        self.assertIn("251920138697", res)
        self.assertIn("920138697", res)
        self.assertIn("+251920138697", res)

        # Formats with leading 0
        res2 = normalize_phone("0911223344")
        self.assertIn("+251911223344", res2)
        self.assertIn("911223344", res2)

    def test_clean_telegram_caption(self):
        """Tests caption length constraints and HTML tag closure."""
        short_text = "<b>Report Card</b>: Grade 9"
        self.assertEqual(clean_telegram_caption(short_text), short_text)

        long_text = "<b>Header</b>\n" + ("A" * 1500)
        cleaned = clean_telegram_caption(long_text, max_length=500)
        self.assertLessEqual(len(cleaned), 600)

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_onboarding_greetings_and_help(self, mock_send):
        """Greetings and help commands should prompt for onboarding, never 'Record Not Found'."""
        greetings = ['hi', 'hello', 'hey', 'help', '/help', 'selam', 'ሰላም', 'menu', 'start']
        for g in greetings:
            res = TelegramBotHandler.handle_incoming_message({'chat': {'id': '999001'}, 'text': g})
            self.assertEqual(res['status'], 'prompted_for_linking')
            mock_send.assert_called()

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_link_by_parent_phone(self, mock_send):
        """Parents sharing their phone should link directly and show children."""
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '1141914973'},
            'text': '0920138697'
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['role'], 'PARENT')
        self.assertEqual(res['user'], 'parent_mohammed')

        # Check DB link
        link = TelegramAccountLink.objects.get(user=self.parent_user)
        self.assertEqual(link.telegram_chat_id, '1141914973')
        self.assertTrue(link.is_verified)

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_link_by_telegram_contact_card(self, mock_send):
        """Telegram contact card sharing should link the parent."""
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '1141914973'},
            'contact': {'phone_number': '251920138697', 'first_name': 'Mohammed'}
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['user'], 'parent_mohammed')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_link_by_student_id_and_deep_link(self, mock_send):
        """Deep link with underscores (/start STU_SEA_9A02) must link the student's guardian."""
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '22334455'},
            'text': '/start STU_SEA_9A02'
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['role'], 'PARENT')
        self.assertEqual(res['user'], 'parent_mohammed')

        # Also direct Student ID text
        res2 = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '22334455'},
            'text': 'STU-SEA-9A02'
        })
        self.assertEqual(res2['status'], 'linked')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_link_standalone_student_directly(self, mock_send):
        """If student has no guardian profile, linking attaches to student's user account."""
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '33445566'},
            'text': 'STU-SEA-10B01'
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['role'], 'STUDENT')
        self.assertEqual(res['user'], 'stu_solo')

        link = TelegramAccountLink.objects.get(user=self.standalone_student_user)
        self.assertEqual(link.telegram_chat_id, '33445566')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_link_teacher_by_employee_id(self, mock_send):
        """Teachers can link their account via employee ID or phone."""
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '55667788'},
            'text': 'EMP-SEA-042'
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['role'], 'TEACHER')
        self.assertEqual(res['user'], 'teacher_almaz')

        link = TelegramAccountLink.objects.get(user=self.teacher_user)
        self.assertEqual(link.telegram_chat_id, '55667788')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_relink_different_user_avoids_unique_constraint(self, mock_send):
        """Switching a Telegram chat ID from one user to another must not trigger IntegrityError."""
        # First link chat_id 777 to parent
        TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '777000'},
            'text': '0920138697'
        })
        self.assertEqual(TelegramAccountLink.objects.get(user=self.parent_user).telegram_chat_id, '777000')

        # Now link same chat_id 777 to teacher (e.g. shared device or re-registration)
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '777000'},
            'text': 'EMP-SEA-042'
        })
        self.assertEqual(res['status'], 'linked')
        self.assertEqual(res['user'], 'teacher_almaz')

        # Parent's old link has been released, teacher holds it now
        parent_link = TelegramAccountLink.objects.get(user=self.parent_user)
        self.assertIsNone(parent_link.telegram_chat_id)
        self.assertFalse(parent_link.is_verified)

        teacher_link = TelegramAccountLink.objects.get(user=self.teacher_user)
        self.assertEqual(teacher_link.telegram_chat_id, '777000')
        self.assertTrue(teacher_link.is_verified)

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_status_command(self, mock_send):
        """Tests /status command for linked and unlinked users."""
        # Unlinked status
        res_unlinked = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '999999'},
            'text': '/status'
        })
        self.assertEqual(res_unlinked['status'], 'status_checked')

        # Link user first
        TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '999999'},
            'text': '0920138697'
        })

        # Linked status
        res_linked = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '999999'},
            'text': '/status'
        })
        self.assertEqual(res_linked['status'], 'status_checked')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.send_message', return_value=True)
    def test_welcome_back_message(self, mock_send):
        """When already-linked user sends /start, greet them with welcome back and list of children."""
        TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '888888'},
            'text': '0920138697'
        })

        # Now send plain /start
        res = TelegramBotHandler.handle_incoming_message({
            'chat': {'id': '888888'},
            'text': '/start'
        })
        self.assertEqual(res['status'], 'welcome_back')

    @patch('apps.notifications.telegram_bot.TelegramBotHandler.sync_updates', return_value=None)
    @patch('apps.notifications.telegram_bot.TelegramBotHandler.get_token', return_value='test-token-not-real')
    def test_poller_thread_start_and_stop(self, mock_token, mock_sync):
        """Verify background poller starts daemon thread and can be stopped cleanly."""
        TelegramBotHandler.start_background_poller(interval=10)
        self.assertTrue(TelegramBotHandler._poller_running)
        self.assertIsNotNone(TelegramBotHandler._poller_thread)

        # Stop
        TelegramBotHandler.stop_background_poller()
        self.assertFalse(TelegramBotHandler._poller_running)
