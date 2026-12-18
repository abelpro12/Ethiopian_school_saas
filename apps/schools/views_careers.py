import datetime
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q

from apps.schools.models import School
from apps.teachers.models import (
    TeacherVacancy, TeacherApplication, VacancyStatus,
    CandidateApplicationStatus, EmploymentStatus
)
from apps.academics.models import Subject
from apps.audit.services import AuditService


def get_seattle_school():
    """Helper to retrieve the Seattle Academy school instance."""
    return School.objects.filter(
        Q(code='SEA') | Q(code='SEATTLE') | Q(name__icontains='SEATTLE')
    ).first()


def ensure_sample_vacancies(school):
    """Ensure Seattle Academy has open vacancies for prospective applicants."""
    if not school:
        return
    if not TeacherVacancy.objects.filter(school=school).exists():
        math = Subject.objects.filter(school=school, name__icontains='Math').first()
        phys = Subject.objects.filter(school=school, name__icontains='Physics').first()
        eng = Subject.objects.filter(school=school, name__icontains='English').first()

        TeacherVacancy.objects.create(
            school=school,
            title='Senior Mathematics Teacher (Grades 10–12)',
            subject=math,
            required_qualification='B.Sc. or M.Sc. in Mathematics or Mathematics Education',
            min_years_experience=3,
            employment_type=EmploymentStatus.FULL_TIME,
            open_positions=2,
            application_deadline=datetime.date(2026, 12, 15),
            description='Instruct advanced high school algebra, geometry, and calculus. Prepare students for national entrance examinations using Seattle Academy rubric evaluation standards.',
            requirements='Proven high school teaching track record, strong mathematical pedagogy, fluency in English, competency with modern educational technology.',
            status=VacancyStatus.OPEN,
            is_featured=True
        )
        TeacherVacancy.objects.create(
            school=school,
            title='Physics & STEM Robotics Instructor (Grades 9–12)',
            subject=phys,
            required_qualification='B.Sc. in Physics or Mechatronics / Electrical Engineering',
            min_years_experience=2,
            employment_type=EmploymentStatus.FULL_TIME,
            open_positions=1,
            application_deadline=datetime.date(2026, 12, 20),
            description='Lead secondary physics curriculum and mentor student robotics teams for national and international competitions (AI for Good Geneva).',
            requirements='Hands-on robotics laboratory experience, Arduino/Python robotics kits, enthusiasm for project-based STEM innovation.',
            status=VacancyStatus.OPEN,
            is_featured=True
        )
        TeacherVacancy.objects.create(
            school=school,
            title='High School English Language & Literature Teacher',
            subject=eng,
            required_qualification='B.A. or B.Ed. in English Language & Literature',
            min_years_experience=2,
            employment_type=EmploymentStatus.FULL_TIME,
            open_positions=2,
            application_deadline=datetime.date(2026, 12, 25),
            description='Instruct grades 9-11 in advanced English comprehension, argumentative essay writing, and world literature.',
            requirements='Excellent written & verbal English fluency, creative teaching methodologies, dedicated to holistic student character growth.',
            status=VacancyStatus.OPEN,
            is_featured=True
        )
        TeacherVacancy.objects.create(
            school=school,
            title='Kindergarten & Primary Lead Educator (KG & Grades 1–4)',
            required_qualification='Degree or Diploma in Early Childhood Education / Primary Teaching',
            min_years_experience=2,
            employment_type=EmploymentStatus.FULL_TIME,
            open_positions=3,
            application_deadline=datetime.date(2026, 12, 30),
            description='Nurture young learners in foundational phonics, numeracy, creative expression, and motor skill development.',
            requirements='Compassionate demeanor, certified early childhood pedagogy, bilingual proficiency (Amharic & English).',
            status=VacancyStatus.OPEN,
            is_featured=True
        )


def seattle_academy_careers_view(request):
    """Public Careers & Faculty Recruitment portal for Seattle Academy."""
    school = get_seattle_school()
    ensure_sample_vacancies(school)

    vacancies = TeacherVacancy.objects.filter(
        school=school, status=VacancyStatus.OPEN
    ).select_related('department', 'subject').order_by('application_deadline')

    context = {
        'school': school,
        'vacancies': vacancies,
        'total_vacancies': vacancies.count(),
    }
    return render(request, 'public/seattle_academy_careers.html', context)


def seattle_academy_teacher_apply_view(request, vacancy_id=None):
    """
    Public Teacher Job Application view — no login required.
    Allows candidate educators to submit their qualifications and CV for an open vacancy.
    """
    school = get_seattle_school()
    ensure_sample_vacancies(school)

    open_vacancies = TeacherVacancy.objects.filter(
        school=school, status=VacancyStatus.OPEN
    ).order_by('title')

    selected_vacancy = None
    if vacancy_id:
        selected_vacancy = get_object_or_404(TeacherVacancy, id=vacancy_id, school=school)
    elif open_vacancies.exists():
        selected_vacancy = open_vacancies.first()

    if request.method == 'POST':
        target_vac_id = request.POST.get('vacancy_id') or (selected_vacancy.id if selected_vacancy else None)
        vacancy = get_object_or_404(TeacherVacancy, id=target_vac_id, school=school)

        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        highest_qualification = request.POST.get('highest_qualification', '').strip()
        specialization = request.POST.get('specialization', '').strip()
        experience_str = request.POST.get('years_of_experience', '0')
        cover_letter = request.POST.get('cover_letter', '').strip()
        cv_resume = request.FILES.get('cv_resume')

        try:
            years_of_experience = max(0, int(experience_str))
        except (ValueError, TypeError):
            years_of_experience = 0

        if not first_name or not last_name or not email or not phone or not highest_qualification:
            messages.error(request, "Please fill in all mandatory fields (First Name, Last Name, Email, Phone, and Qualification).")
            return render(request, 'public/seattle_academy_teacher_apply.html', {
                'school': school,
                'open_vacancies': open_vacancies,
                'selected_vacancy': vacancy,
                'form_data': request.POST,
            })

        application = TeacherApplication.objects.create(
            school=school,
            vacancy=vacancy,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            highest_qualification=highest_qualification,
            specialization=specialization,
            years_of_experience=years_of_experience,
            cv_resume=cv_resume,
            cover_letter=cover_letter,
            status=CandidateApplicationStatus.SUBMITTED
        )

        AuditService.log_action(
            school=school,
            user=None,
            action='PUBLIC_TEACHER_APPLICATION_SUBMITTED',
            object_type='TeacherApplication',
            object_id=str(application.id),
            details={
                'candidate_name': f"{first_name} {last_name}",
                'vacancy': vacancy.title,
                'email': email,
                'phone': phone
            }
        )

        context = {
            'school': school,
            'application': application,
            'vacancy': vacancy,
            'reference_id': f"TCH-APP-{school.code}-{application.id:04d}",
            'submitted': True,
        }
        return render(request, 'public/seattle_academy_teacher_apply.html', context)

    context = {
        'school': school,
        'open_vacancies': open_vacancies,
        'selected_vacancy': selected_vacancy,
        'form_data': {},
        'submitted': False,
    }
    return render(request, 'public/seattle_academy_teacher_apply.html', context)


def seattle_academy_apply_redirect(request):
    """Direct redirect from Seattle Academy website to student admission form."""
    return redirect('/students/apply/?school_code=SEA')
