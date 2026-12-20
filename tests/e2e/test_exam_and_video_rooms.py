"""Browser tests for the two pages that post JSON from JavaScript with a CSRF header.

The CSRF cookie is HttpOnly, so these pages read the token from the template and send it as
X-CSRFToken. Unit tests only check the token is on the page; these click through the real page
and check the request is accepted and the database changes.
"""
import datetime
import os
import time
import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

try:
    from playwright.sync_api import expect
    pytestmark = [pytest.mark.django_db(transaction=True)]
except ImportError:
    expect = None
    if os.environ.get('CI'):
        raise RuntimeError("Playwright is not installed in CI; E2E tests must run, not be skipped.")
    pytestmark = [
        pytest.mark.django_db(transaction=True),
        pytest.mark.skip(reason="Playwright is not installed in the current local environment"),
    ]

from apps.academics.models import AcademicPeriod, AcademicYear, Grade, Section, Stream, Subject
from apps.accounts.models import User, UserRole
from apps.enrollment.models import StudentEnrollment
from apps.examinations.models import (
    AttemptStatus, ExamProctoringLog, ExamQuestion, OnlineExam, OnlineExamStatus, QuestionOption,
    QuestionType, StudentAnswer, StudentExamAttempt,
)
from apps.students.models import StudentProfile, StudentStatus
from apps.tenants.models import School, SchoolStatus
from apps.video_calls.models import MeetingAttendance, VideoMeeting

PASSWORD = "Password123!"


def _block_third_party_media(page):
    """Keep the tests offline-safe: the video page loads Jitsi from meet.jit.si."""
    page.route("**/meet.jit.si/**", lambda route: route.abort())


def _login(page, live_server, username):
    page.goto(f"{live_server.url}{reverse('login')}")
    page.fill("input[name='username']", username)
    page.fill("input[name='password']", PASSWORD)
    page.click("button[type='submit']")
    page.wait_for_load_state("networkidle")
    assert reverse('login') not in page.url, "login failed"


def _make_exam(enable_proctoring):
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Exam School {uid}", code=f"EX{uid.upper()}", subdomain=f"ex-{uid}",
                                   status=SchoolStatus.ACTIVE, is_active=True)
    year = AcademicYear.objects.create(
        school=school, name="2016 E.C.", ethiopian_year=2016, is_active=True,
        gregorian_start_date=datetime.date(2023, 9, 11), gregorian_end_date=datetime.date(2024, 7, 7))
    period = AcademicPeriod.objects.create(
        school=school, academic_year=year, name="Semester 1", is_current=True,
        start_date=year.gregorian_start_date, end_date=year.gregorian_start_date + datetime.timedelta(days=120))
    stream = Stream.objects.create(school=school, name="Natural Science", code="NAT")
    grade = Grade.objects.create(school=school, level=11, name="Grade 11", stream_type="NAT")
    section = Section.objects.create(school=school, grade=grade, stream=stream, name="11-A")
    subject = Subject.objects.create(school=school, code="PHYS11", name="Physics", grade=grade, stream=stream)
    teacher = User.objects.create_user(username=f"teacher_{uid}", password=PASSWORD, school=school,
                                       role=UserRole.TEACHER)
    student = User.objects.create_user(username=f"student_{uid}", password=PASSWORD, school=school,
                                       role=UserRole.STUDENT, first_name="Chala")
    profile = StudentProfile.objects.create(school=school, user=student, student_id=f"STU-{uid}",
                                            first_name="Chala", last_name="Bekele", gender="M",
                                            status=StudentStatus.ACTIVE)
    StudentEnrollment.objects.create(school=school, student=profile, academic_year=year, grade=grade,
                                     stream=stream, section=section, status='ACTIVE')
    now = timezone.now()
    exam = OnlineExam.objects.create(
        school=school, academic_year=year, period=period, subject=subject, grade=grade, section=section,
        title="Physics Midterm", start_time=now - datetime.timedelta(hours=1),
        end_time=now + datetime.timedelta(hours=5), duration_minutes=60, total_marks=Decimal('40'),
        pass_mark=Decimal('20'), status=OnlineExamStatus.PUBLISHED, enable_proctoring=enable_proctoring,
        max_violations_allowed=3, created_by=teacher,
        shuffle_questions=False, shuffle_options=False)  # fixed order so the test knows what is on screen
    mcq = ExamQuestion.objects.create(school=school, online_exam=exam, question_text="What is the unit of force?",
                                      question_type=QuestionType.MCQ, points=Decimal('20'), order=0)
    QuestionOption.objects.create(school=school, question=mcq, option_text="Joule", is_correct=False, order=0)
    newton = QuestionOption.objects.create(school=school, question=mcq, option_text="Newton", is_correct=True,
                                           order=1)
    short = ExamQuestion.objects.create(school=school, online_exam=exam,
                                        question_text="Name Newton's first law.",
                                        question_type=QuestionType.SHORT_ANSWER, points=Decimal('20'), order=1,
                                        correct_short_answer="Inertia")
    return {'exam': exam, 'student': student, 'mcq': mcq, 'newton': newton, 'short': short}


def test_exam_room_saves_answers(page, live_server):
    """Choosing an option and typing an answer both reach the server and are stored."""
    data = _make_exam(enable_proctoring=False)
    _login(page, live_server, data['student'].username)
    page.goto(f"{live_server.url}{reverse('examinations:student_room', args=[data['exam'].id])}")
    expect(page.get_by_text("What is the unit of force?")).to_be_visible()

    save_url = reverse('examinations:save_answer_api')
    with page.expect_response(lambda r: save_url in r.url) as resp_info:
        page.get_by_text("Newton", exact=True).click()
    resp = resp_info.value
    assert resp.status == 200, resp.text()
    assert resp.json()['success'] is True

    attempt = StudentExamAttempt.objects.get(online_exam=data['exam'], student=data['student'])
    answer = StudentAnswer.objects.get(attempt=attempt, question=data['mcq'])
    assert list(answer.selected_options.all()) == [data['newton']]

    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("Name Newton's first law.")).to_be_visible()
    with page.expect_response(lambda r: save_url in r.url) as resp_info:
        page.locator("input[type='text']").fill("Inertia")
    assert resp_info.value.status == 200, resp_info.value.text()
    assert StudentAnswer.objects.get(attempt=attempt, question=data['short']).text_response == "Inertia"
    attempt.refresh_from_db()
    assert attempt.status == AttemptStatus.IN_PROGRESS


def test_exam_room_reports_proctoring_events(page, live_server):
    """A right-click during a proctored exam is logged, and one event does not end the exam."""
    data = _make_exam(enable_proctoring=True)
    _login(page, live_server, data['student'].username)
    page.goto(f"{live_server.url}{reverse('examinations:student_room', args=[data['exam'].id])}")
    expect(page.get_by_text("What is the unit of force?")).to_be_attached()

    log_url = reverse('examinations:log_proctoring_api')
    with page.expect_response(lambda r: log_url in r.url) as resp_info:
        page.mouse.click(10, 10, button="right")
    resp = resp_info.value
    assert resp.status == 200, resp.text()
    body = resp.json()
    assert body['success'] is True
    assert body['should_auto_submit'] is False

    attempt = StudentExamAttempt.objects.get(online_exam=data['exam'], student=data['student'])
    assert ExamProctoringLog.objects.filter(attempt=attempt, event_type='RIGHT_CLICK').exists()
    attempt.refresh_from_db()
    assert attempt.status == AttemptStatus.IN_PROGRESS


def test_guest_video_room_logs_join_and_leave(page, live_server):
    """A guest joins by name, the page reports them present, and Leave Room records when they left."""
    uid = uuid.uuid4().hex[:6]
    school = School.objects.create(name=f"Video School {uid}", code=f"VD{uid.upper()}", subdomain=f"vd-{uid}",
                                   status=SchoolStatus.ACTIVE, is_active=True)
    host = User.objects.create_user(username=f"host_{uid}", password=PASSWORD, school=school,
                                    role=UserRole.TEACHER)
    meeting = VideoMeeting.objects.create(school=school, title="Parent meeting", host=host,
                                          room_name=f"e2e-room-{uid}", allow_guest_access=True)

    _block_third_party_media(page)
    page.goto(f"{live_server.url}{meeting.get_guest_url()}")
    page.fill("input[name='guest_name']", "Ato Guest")

    attendance_url = reverse('video_calls:api_attendance', args=[meeting.id])

    def ping(action):
        return lambda r: attendance_url in r.url and f'"action":"{action}"' in (r.request.post_data or '')

    with page.expect_response(ping('join')) as join_info:
        page.get_by_role("button", name="Enter Live Video Room").click()
    join = join_info.value
    assert join.status == 200, join.text()
    assert join.json()['status'] == 'ok'

    attendance = MeetingAttendance.objects.get(meeting=meeting, is_guest=True, guest_name="Ato Guest")
    assert attendance.left_at is None

    # Leave Room sends the leave ping and then reloads the page, so the browser may never hand
    # the response back to the test. Wait for the request to go out, then check the database.
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_request(lambda r: attendance_url in r.url and '"action":"leave"' in (r.post_data or '')):
        page.get_by_role("button", name="Leave Room").click()

    deadline = time.monotonic() + 10
    while True:
        attendance.refresh_from_db()
        if attendance.left_at is not None or time.monotonic() > deadline:
            break
        time.sleep(0.2)
    assert attendance.left_at is not None, "the leave ping never reached the server"
