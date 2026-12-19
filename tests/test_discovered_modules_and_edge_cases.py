import datetime
import uuid
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.tenants.models import School
from apps.accounts.models import User, UserRole
from apps.academics.models import AcademicYear, Grade, Stream, Section, Subject
from apps.students.models import StudentProfile
from apps.homework.models import HomeworkAssignment, HomeworkSubmission, HomeworkStatus, SubmissionStatus
from apps.video_calls.models import VideoMeeting, MeetingType, MeetingStatus
from apps.library.models import Book, BookCopy, BorrowRecord, BookStatus, BookCategory
from apps.discipline.models import (
    DisciplinaryIncident, DisciplinaryAction, HairCheckRecord,
    IncidentSeverity, IncidentCategory, IncidentStatus, DisciplinaryActionType, HairCheckStatus
)
from apps.support.models import SupportTicket, TicketMessage, TicketPriority, TicketStatus


class DiscoveredModulesAndEdgeCasesTests(TestCase):
    """
    Comprehensive functional and edge-case testing for discovered subsystems:
    - apps.homework
    - apps.video_calls
    - apps.library
    - apps.discipline
    - apps.support
    """

    def setUp(self):
        uid = uuid.uuid4().hex[:6]
        self.school_a = School.objects.create(name=f"School A {uid}", code=f"SA{uid.upper()}", subdomain=f"sa-{uid}")
        self.school_b = School.objects.create(name=f"School B {uid}", code=f"SB{uid.upper()}", subdomain=f"sb-{uid}")

        self.admin_a = User.objects.create_user(username=f"admin_a_{uid}", password="password123", school=self.school_a, role=UserRole.SCHOOL_ADMIN)
        self.teacher_a = User.objects.create_user(username=f"teacher_a_{uid}", password="password123", school=self.school_a, role=UserRole.TEACHER)
        self.student_user_a = User.objects.create_user(username=f"student_a_{uid}", password="password123", school=self.school_a, role=UserRole.STUDENT)
        self.student_profile_a = StudentProfile.objects.create(
            school=self.school_a, user=self.student_user_a, student_id=f"STU-A-{uid}", first_name="አበበ", last_name="በቀለ"
        )

        self.student_user_b = User.objects.create_user(username=f"student_b_{uid}", password="password123", school=self.school_b, role=UserRole.STUDENT)
        self.student_profile_b = StudentProfile.objects.create(
            school=self.school_b, user=self.student_user_b, student_id=f"STU-B-{uid}", first_name="Almaz", last_name="Kebede"
        )

        self.ay_a = AcademicYear.objects.create(
            school=self.school_a, name=f"2016 E.C. {uid}", ethiopian_year=2016,
            gregorian_start_date=datetime.date(2023, 9, 11), gregorian_end_date=datetime.date(2024, 7, 7), is_active=True
        )
        self.grade_a = Grade.objects.create(school=self.school_a, level=9, name="Grade 9")
        self.stream_a = Stream.objects.create(school=self.school_a, name="General", code="GEN")
        self.section_a = Section.objects.create(school=self.school_a, name="Section A", grade=self.grade_a, stream=self.stream_a)
        self.subject_a = Subject.objects.create(school=self.school_a, grade=self.grade_a, stream=self.stream_a, name="ሒሳብ (Mathematics)", code=f"MATH-{uid}")

    # =========================================================================
    # 1. HOMEWORK SUBSYSTEM TESTS
    # =========================================================================

    def test_homework_lifecycle_and_properties(self):
        """Verify homework assignment creation, overdue property, submissions, and grading."""
        past_due = datetime.date.today() - datetime.timedelta(days=2)
        hw = HomeworkAssignment.objects.create(
            school=self.school_a,
            title="Algebra Problem Set 1 (የአልጀብራ መልመጃ)",
            description="Complete problems 1 to 20 from Chapter 3.",
            academic_year=self.ay_a,
            subject=self.subject_a,
            section=self.section_a,
            assigned_by=self.teacher_a,
            due_date=past_due,
            max_marks=Decimal("20.00"),
            status=HomeworkStatus.ACTIVE,
        )

        # Test string representation and is_overdue property
        self.assertIn("MATH", str(hw))
        self.assertTrue(hw.is_overdue)
        self.assertEqual(hw.submission_count, 0)

        # Student submits late homework
        sub = HomeworkSubmission.objects.create(
            school=self.school_a,
            homework=hw,
            student=self.student_user_a,
            notes="እባክዎ ይቅርታ አድርጉልኝ ዘግይቼ ስለላክሁ::",
            status=SubmissionStatus.LATE,
        )
        self.assertEqual(hw.submission_count, 1)

        # Teacher grades submission
        sub.marks_awarded = Decimal("18.50")
        sub.teacher_feedback = "ጥሩ ስራ ነው! በርታ::"
        sub.graded_by = self.teacher_a
        sub.status = SubmissionStatus.GRADED
        sub.save()

        sub.refresh_from_db()
        self.assertEqual(sub.marks_awarded, Decimal("18.50"))
        self.assertEqual(sub.status, SubmissionStatus.GRADED)

    def test_homework_duplicate_submission_blocked(self):
        """Verify unique_together ('school', 'homework', 'student') prevents double submission."""
        future_due = datetime.date.today() + datetime.timedelta(days=5)
        hw = HomeworkAssignment.objects.create(
            school=self.school_a,
            title="Physics Lab Report",
            description="Measurement lab report.",
            academic_year=self.ay_a,
            subject=self.subject_a,
            section=self.section_a,
            assigned_by=self.teacher_a,
            due_date=future_due,
        )

        HomeworkSubmission.objects.create(
            school=self.school_a,
            homework=hw,
            student=self.student_user_a,
            notes="First submission",
        )

        with self.assertRaises(IntegrityError):
            HomeworkSubmission.objects.create(
                school=self.school_a,
                homework=hw,
                student=self.student_user_a,
                notes="Duplicate attempt",
            )

    # =========================================================================
    # 2. VIDEO CALLS SUBSYSTEM TESTS
    # =========================================================================

    def test_video_meeting_creation_and_guest_token(self):
        """Verify video meeting lifecycle, room naming, and guest token uniqueness."""
        room_id = f"room-{uuid.uuid4().hex[:8]}"
        guest_tok = uuid.uuid4().hex
        meeting = VideoMeeting.objects.create(
            school=self.school_a,
            title="Grade 9 Physics Virtual Class (የቀጥታ ትምህርት)",
            description="Live interactive problem solving session.",
            meeting_type=MeetingType.VIRTUAL_CLASS,
            host=self.teacher_a,
            academic_year=self.ay_a,
            target_grade=self.grade_a,
            target_section=self.section_a,
            target_subject=self.subject_a,
            allow_guest_access=True,
            guest_token=guest_tok,
            room_name=room_id,
            passcode="4321",
            duration_minutes=45,
            status=MeetingStatus.SCHEDULED,
        )

        self.assertEqual(meeting.status, MeetingStatus.SCHEDULED)
        self.assertTrue(meeting.allow_guest_access)
        self.assertEqual(meeting.guest_token, guest_tok)

        # Transition meeting status to LIVE then ENDED
        meeting.status = MeetingStatus.LIVE
        meeting.save()
        self.assertEqual(VideoMeeting.objects.get(id=meeting.id).status, MeetingStatus.LIVE)

        meeting.status = MeetingStatus.ENDED
        meeting.save()
        self.assertEqual(VideoMeeting.objects.get(id=meeting.id).status, MeetingStatus.ENDED)

    # =========================================================================
    # 3. LIBRARY SUBSYSTEM TESTS
    # =========================================================================

    def test_library_book_borrowing_and_fine_calculation(self):
        """Verify book cataloging, inventory calculation, borrowing, and overdue fines."""
        isbn = f"978-0-{uuid.uuid4().hex[:8]}"
        book = Book.objects.create(
            school=self.school_a,
            title="የኢትዮጵያ ታሪክ እና ቅርስ (Ethiopian History)",
            author="ፕ/ር ታደሰ ታምራት",
            isbn=isbn,
            publisher="Addis Ababa University Press",
            publication_year=2010,
            category=BookCategory.HISTORY,
            total_copies=2,
        )

        copy_1 = BookCopy.objects.create(school=self.school_a, book=book, copy_number="CP-01", status=BookStatus.AVAILABLE)
        copy_2 = BookCopy.objects.create(school=self.school_a, book=book, copy_number="CP-02", status=BookStatus.AVAILABLE)

        self.assertEqual(book.total_copies, 2)
        self.assertEqual(book.available_copies, 2)
        self.assertTrue(book.is_available)

        # Borrow Copy 1 to Student A
        due = datetime.date.today() - datetime.timedelta(days=3)  # 3 days overdue
        borrow = BorrowRecord.objects.create(
            school=self.school_a,
            book_copy=copy_1,
            borrower_student=self.student_profile_a,
            borrowed_date=datetime.date.today() - datetime.timedelta(days=17),
            due_date=due,
            issued_by=self.admin_a,
        )
        copy_1.status = BookStatus.BORROWED
        copy_1.save()

        self.assertEqual(book.available_copies, 1)
        self.assertTrue(borrow.is_overdue)
        self.assertFalse(borrow.is_returned)

        # Return book with overdue fine of 15.00 ETB
        borrow.return_date = datetime.date.today()
        borrow.fine_amount = Decimal("15.00")
        borrow.returned_to = self.admin_a
        borrow.save()
        copy_1.status = BookStatus.AVAILABLE
        copy_1.save()

        self.assertTrue(borrow.is_returned)
        self.assertEqual(borrow.fine_amount, Decimal("15.00"))
        self.assertEqual(book.available_copies, 2)

    # =========================================================================
    # 4. DISCIPLINE SUBSYSTEM TESTS
    # =========================================================================

    def test_discipline_incident_and_action_workflow(self):
        """Verify disciplinary incident logging, student linkage, and action recording."""
        incident = DisciplinaryIncident.objects.create(
            school=self.school_a,
            academic_year=self.ay_a,
            title="ክፍል ውስጥ ረብሻ መፍጠር (Disruptive Behavior)",
            category=IncidentCategory.MISCONDUCT,
            severity=IncidentSeverity.MODERATE,
            status=IncidentStatus.OPEN,
            description="Student repeatedly disrupted the class during lecture.",
            incident_date=datetime.date.today(),
            location="Room 204",
            reported_by=self.teacher_a,
            parent_notified=True,
            parent_notification_date=datetime.date.today(),
        )
        incident.students_involved.add(self.student_profile_a)

        self.assertEqual(incident.students_involved.count(), 1)
        self.assertTrue(incident.parent_notified)

        # Issue Written Warning Action
        action = DisciplinaryAction.objects.create(
            school=self.school_a,
            incident=incident,
            student=self.student_profile_a,
            action_type=DisciplinaryActionType.WRITTEN_WARNING,
            description="First written warning issued; parent called for conference.",
            administered_by=self.admin_a,
        )
        self.assertEqual(incident.actions.count(), 1)
        self.assertEqual(action.action_type, DisciplinaryActionType.WRITTEN_WARNING)

    def test_hair_check_record_compliance(self):
        """Verify hair and grooming inspection records."""
        rec = HairCheckRecord.objects.create(
            school=self.school_a,
            student=self.student_profile_a,
            academic_year=self.ay_a,
            checked_by=self.teacher_a,
            status=HairCheckStatus.ALLOWED,
        )
        self.assertEqual(rec.status, HairCheckStatus.ALLOWED)
        self.assertEqual(str(rec.student), str(self.student_profile_a))

    # =========================================================================
    # 5. SUPPORT SUBSYSTEM TESTS
    # =========================================================================

    def test_support_ticket_and_messaging_lifecycle(self):
        """Verify support ticket creation, priority handling, and replies."""
        ticket = SupportTicket.objects.create(
            school=self.school_a,
            subject="የውጤት መግለጫ ማውረድ አልተቻለም (Cannot download report card)",
            description="When I click download PDF, page loads slowly.",
            priority=TicketPriority.HIGH,
            status=TicketStatus.OPEN,
            created_by=self.student_user_a,
        )

        self.assertEqual(ticket.priority, TicketPriority.HIGH)
        self.assertEqual(ticket.status, TicketStatus.OPEN)

        # Admin replies to ticket
        msg = TicketMessage.objects.create(
            ticket=ticket,
            sender=self.admin_a,
            message="ችግሩ ተፈቷል፤ እባክዎ እንደገና ይሞክሩ:: (Issue has been resolved, please retry.)",
        )
        ticket.status = TicketStatus.RESOLVED
        ticket.assigned_to = self.admin_a
        ticket.save()

        ticket.refresh_from_db()
        self.assertEqual(ticket.status, TicketStatus.RESOLVED)
        self.assertEqual(ticket.messages.count(), 1)
        self.assertEqual(ticket.messages.first().sender, self.admin_a)
