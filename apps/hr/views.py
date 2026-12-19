from decimal import Decimal, ROUND_HALF_UP
from django.shortcuts import render, redirect, get_object_or_404
from django.views.generic import View, TemplateView, DetailView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import User, UserRole
from apps.teachers.models import StaffProfile, TeacherProfile, StaffLeaveRequest
from apps.attendance.models import StaffAttendanceRecord, StaffAttendanceStatus
from .models import (
    StaffContract, SalaryStructure, ItemType, PayrollPeriod,
    Payslip, PayslipItem, PayslipStatus, LateDeductionPolicy, StaffPerformanceReview
)
from .forms import (
    StaffContractForm, PayrollPeriodForm, StaffPerformanceReviewForm
)
from apps.platform_management.decorators import school_context_required
from django.utils.decorators import method_decorator


def get_school(request):
    return getattr(request, 'school', None) or getattr(request.user, 'school', None)


@method_decorator(school_context_required, name='dispatch')
class HRDashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'hr/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        school = get_school(self.request)
        
        # Staff Counts
        teachers_count = TeacherProfile.objects.filter(school=school).count() if school else 0
        other_staff_count = StaffProfile.objects.filter(school=school).count() if school else 0
        active_contracts = StaffContract.objects.filter(school=school, status='ACTIVE').count() if school else 0
        
        # Payroll metrics
        latest_payroll = PayrollPeriod.objects.filter(school=school).first() if school else None
        total_payroll_cost = Payslip.objects.filter(school=school, payroll_period=latest_payroll).aggregate(total=Sum('net_salary'))['total'] or 0 if (school and latest_payroll) else 0
        
        # Pending leave requests
        pending_leaves = StaffLeaveRequest.objects.filter(school=school, status='PENDING').count() if school else 0
        
        # Recent Performance Reviews
        recent_reviews = StaffPerformanceReview.objects.filter(school=school).order_by('-review_date')[:5] if school else []

        context.update({
            'teachers_count': teachers_count,
            'other_staff_count': other_staff_count,
            'total_staff': teachers_count + other_staff_count,
            'active_contracts': active_contracts,
            'latest_payroll': latest_payroll,
            'total_payroll_cost': total_payroll_cost,
            'pending_leaves': pending_leaves,
            'recent_reviews': recent_reviews,
            'title': 'HR & Payroll Dashboard'
        })
        return context


class ContractListView(LoginRequiredMixin, View):
    template_name = 'hr/contracts.html'

    def get(self, request):
        school = get_school(request)
        contracts = StaffContract.objects.filter(school=school).select_related('staff_user').order_by('-start_date') if school else []
        form = StaffContractForm()
        if school:
            form.fields['staff_user'].queryset = User.objects.filter(school=school, role__in=[UserRole.TEACHER, UserRole.SCHOOL_ADMIN, UserRole.REGISTRAR, UserRole.ACCOUNTANT, UserRole.HR_MANAGER])

        context = {
            'contracts': contracts,
            'form': form,
            'title': 'Staff Contracts & Terms'
        }
        return render(request, self.template_name, context)

    def post(self, request):
        school = get_school(request)
        form = StaffContractForm(request.POST, request.FILES)
        if form.is_valid():
            contract = form.save(commit=False)
            contract.school = school
            contract.save()
            messages.success(request, f'Contract created for {contract.staff_user.get_full_name()}.')
            return redirect('hr:contracts')

        contracts = StaffContract.objects.filter(school=school).select_related('staff_user') if school else []
        return render(request, self.template_name, {'contracts': contracts, 'form': form, 'title': 'Staff Contracts & Terms'})


class PayrollListView(LoginRequiredMixin, View):
    template_name = 'hr/payroll_list.html'

    def get(self, request):
        school = get_school(request)
        periods = PayrollPeriod.objects.filter(school=school) if school else []
        form = PayrollPeriodForm()
        context = {
            'periods': periods,
            'form': form,
            'title': 'Payroll Periods'
        }
        return render(request, self.template_name, context)

    def post(self, request):
        school = get_school(request)
        form = PayrollPeriodForm(request.POST)
        if form.is_valid():
            period = form.save(commit=False)
            period.school = school
            period.save()
            messages.success(request, f'Payroll period "{period.name}" created.')
            return redirect('hr:payroll_list')
        
        periods = PayrollPeriod.objects.filter(school=school) if school else []
        return render(request, self.template_name, {'periods': periods, 'form': form, 'title': 'Payroll Periods'})


class ProcessPayrollView(LoginRequiredMixin, View):
    # Every school employee role (super admins belong to the platform, not a school's payroll)
    PAYROLL_ROLES = [r for r in (UserRole.SCHOOL_ADMIN, UserRole.PRINCIPAL, UserRole.REGISTRAR, UserRole.ACCOUNTANT,
                                 UserRole.HR_MANAGER, UserRole.LIBRARIAN, UserRole.TEACHER)]

    def post(self, request, period_id):
        school = get_school(request)
        period = get_object_or_404(PayrollPeriod, id=period_id, school=school)

        staff_users = User.objects.filter(school=school, is_active=True, role__in=self.PAYROLL_ROLES)
        salary_by_user = {s.staff_user_id: s for s in SalaryStructure.objects.filter(school=school, staff_user__in=staff_users)}
        missing_salary = [u for u in staff_users if u.pk not in salary_by_user]
        paid_user_ids = set(Payslip.objects.filter(school=school, payroll_period=period, status=PayslipStatus.PAID)
                            .values_list('staff_user_id', flat=True))

        working_days = Decimal(str(period.working_days or 22))
        processed = 0

        with transaction.atomic():
            self._process(request, school, period, staff_users, salary_by_user, paid_user_ids, working_days)
            processed = len([u for u in staff_users if u.pk in salary_by_user and u.pk not in paid_user_ids])

        msg = f'Payroll period "{period.name}" calculated for {processed} staff members.'
        if paid_user_ids:
            msg += f' {len(paid_user_ids)} already-paid payslips were left unchanged.'
        messages.success(request, msg)
        if missing_salary:
            names = ', '.join((u.get_full_name() or u.username) for u in missing_salary[:10])
            more = f' and {len(missing_salary) - 10} more' if len(missing_salary) > 10 else ''
            messages.warning(request, f'No payslip for {len(missing_salary)} staff without a salary set up: {names}{more}.')
        return redirect('hr:period_payslips', period_id=period.id)

    def _process(self, request, school, period, staff_users, salary_by_user, paid_user_ids, working_days):
        for staff in staff_users:
            salary_struct = salary_by_user.get(staff.pk)
            if salary_struct is None or staff.pk in paid_user_ids:
                continue

            basic = Decimal(str(salary_struct.basic_salary))
            daily_rate = (basic / working_days).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            allowances_sum = Decimal('0.00')
            deductions_sum = Decimal('0.00')

            # 1. Attendance aggregation for period
            present_count = 0
            unexcused_absent_count = 0
            half_day_count = 0
            late_count = 0
            excused_count = 0
            total_att_deduction = Decimal('0.00')
            equivalent_absent_days = Decimal('0.0')

            payslip, _ = Payslip.objects.get_or_create(
                school=school,
                payroll_period=period,
                staff_user=staff,
                defaults={
                    'basic_salary': basic,
                    'total_allowances': Decimal('0.00'),
                    'total_deductions': Decimal('0.00'),
                    'net_salary': basic,
                    'status': PayslipStatus.GENERATED
                }
            )

            payslip.items.all().delete()

            # 2. Automated Attendance Salary Deductions
            if period.deduct_absences:
                att_records = StaffAttendanceRecord.objects.filter(
                    school=school,
                    staff_user=staff,
                    date__range=(period.start_date, period.end_date)
                )
                present_count = att_records.filter(status=StaffAttendanceStatus.PRESENT).count()
                unexcused_absent_count = att_records.filter(status=StaffAttendanceStatus.ABSENT).count()
                half_day_count = att_records.filter(status=StaffAttendanceStatus.HALF_DAY).count()
                late_count = att_records.filter(status=StaffAttendanceStatus.LATE).count()
                excused_count = att_records.filter(status__in=[StaffAttendanceStatus.EXCUSED, StaffAttendanceStatus.LEAVE]).count()

                equivalent_absent_days = Decimal(str(unexcused_absent_count)) + (Decimal(str(half_day_count)) * Decimal('0.5'))
                absence_deduction = (equivalent_absent_days * daily_rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

                # Late arrival penalty rules
                late_penalty_days = Decimal('0.0')
                if period.late_deduction_policy == LateDeductionPolicy.GRACE_3:
                    penalty_units = late_count // 3
                    late_penalty_days = Decimal(str(penalty_units)) * Decimal('0.5')
                elif period.late_deduction_policy == LateDeductionPolicy.PER_LATE_QUARTER:
                    late_penalty_days = Decimal(str(late_count)) * Decimal('0.25')
                elif period.late_deduction_policy == LateDeductionPolicy.PER_LATE_HALF:
                    late_penalty_days = Decimal(str(late_count)) * Decimal('0.5')

                late_deduction = (late_penalty_days * daily_rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                total_att_deduction = absence_deduction + late_deduction

                if absence_deduction > 0:
                    PayslipItem.objects.create(
                        payslip=payslip,
                        title=f"Attendance Absence Deduction: {equivalent_absent_days} unexcused days (@ {daily_rate} ETB/day)",
                        item_type=ItemType.DEDUCTION,
                        amount=absence_deduction
                    )
                    deductions_sum += absence_deduction

                if late_deduction > 0:
                    PayslipItem.objects.create(
                        payslip=payslip,
                        title=f"Tardiness Penalty: {late_count} late arrivals ({late_penalty_days} days cut @ {daily_rate} ETB/day)",
                        item_type=ItemType.DEDUCTION,
                        amount=late_deduction
                    )
                    deductions_sum += late_deduction

            # 3. Standard Salary Structure Items (allowances, pension, tax)
            for component in salary_struct.components.all():
                comp_amt = (basic * (Decimal(str(component.amount)) / Decimal('100.0'))) if component.is_percentage else Decimal(str(component.amount))
                comp_amt = comp_amt.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                PayslipItem.objects.create(
                    payslip=payslip,
                    title=component.title,
                    item_type=component.type,
                    amount=comp_amt
                )
                if component.type == ItemType.ALLOWANCE:
                    allowances_sum += comp_amt
                else:
                    deductions_sum += comp_amt

            payslip.basic_salary = basic
            payslip.present_days = present_count
            payslip.absent_days = equivalent_absent_days
            payslip.late_days = late_count
            payslip.excused_days = excused_count
            payslip.daily_rate = daily_rate
            payslip.attendance_deduction_total = total_att_deduction
            payslip.total_allowances = allowances_sum
            payslip.total_deductions = deductions_sum
            payslip.net_salary = max(Decimal('0.00'), (basic + allowances_sum) - deductions_sum)
            payslip.status = PayslipStatus.GENERATED
            payslip.save()

        period.is_processed = True
        period.processed_by = request.user
        period.processed_at = timezone.now()
        period.save()


@method_decorator(school_context_required, name='dispatch')
class PeriodPayslipsView(LoginRequiredMixin, View):
    template_name = 'hr/period_payslips.html'

    def get(self, request, period_id):
        school = get_school(request)
        period = get_object_or_404(PayrollPeriod, id=period_id, school=school)
        payslips = period.payslips.filter(school=school).select_related('staff_user').prefetch_related('items').order_by('staff_user__first_name', 'staff_user__last_name')

        total_gross = payslips.aggregate(total=Sum('basic_salary'))['total'] or Decimal('0.00')
        total_allowances = payslips.aggregate(total=Sum('total_allowances'))['total'] or Decimal('0.00')
        total_deductions = payslips.aggregate(total=Sum('total_deductions'))['total'] or Decimal('0.00')
        total_att_deductions = payslips.aggregate(total=Sum('attendance_deduction_total'))['total'] or Decimal('0.00')
        total_net = payslips.aggregate(total=Sum('net_salary'))['total'] or Decimal('0.00')

        context = {
            'period': period,
            'payslips': payslips,
            'total_gross': total_gross,
            'total_allowances': total_allowances,
            'total_deductions': total_deductions,
            'total_att_deductions': total_att_deductions,
            'total_net': total_net,
            'staff_count': payslips.count(),
        }
        return render(request, self.template_name, context)


class PayslipDetailView(LoginRequiredMixin, DetailView):
    model = Payslip
    template_name = 'hr/payslip.html'
    context_object_name = 'payslip'

    def get_queryset(self):
        school = get_school(self.request)
        return Payslip.objects.filter(school=school) if school else Payslip.objects.none()


class PerformanceReviewView(LoginRequiredMixin, View):
    template_name = 'hr/performance.html'

    def get(self, request):
        school = get_school(request)
        reviews = StaffPerformanceReview.objects.filter(school=school).select_related('staff_user', 'reviewer').order_by('-review_date') if school else []
        form = StaffPerformanceReviewForm()
        if school:
            form.fields['staff_user'].queryset = User.objects.filter(school=school, role__in=[UserRole.TEACHER, UserRole.SCHOOL_ADMIN, UserRole.REGISTRAR, UserRole.ACCOUNTANT, UserRole.HR_MANAGER])

        context = {
            'reviews': reviews,
            'form': form,
            'title': 'Staff Performance Reviews'
        }
        return render(request, self.template_name, context)

    def post(self, request):
        school = get_school(request)
        form = StaffPerformanceReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.school = school
            review.reviewer = request.user
            review.save()
            messages.success(request, f'Performance review logged for {review.staff_user.get_full_name()}.')
            return redirect('hr:performance')

        reviews = StaffPerformanceReview.objects.filter(school=school).select_related('staff_user', 'reviewer') if school else []
        return render(request, self.template_name, {'reviews': reviews, 'form': form, 'title': 'Staff Performance Reviews'})
