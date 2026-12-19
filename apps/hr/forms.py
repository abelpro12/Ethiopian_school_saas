from django import forms
from apps.accounts.models import User
from core.permissions.roles import STAFF
from .models import StaffContract, SalaryStructure, AllowanceDeduction, PayrollPeriod, StaffPerformanceReview


class SchoolFormMixin:
    """Attach the school before validation.

    These models refuse to validate without a school, so setting it after
    is_valid() (as the views used to) made every submission fail.
    """
    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        if school is not None:
            self.instance.school = school


class SchoolStaffFormMixin(SchoolFormMixin):
    """Also limit `staff_user` to this school's active staff.

    The choice list is checked on submit too, so a hand-edited request can't attach a
    contract, salary or review to someone at another school.
    """
    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        if 'staff_user' in self.fields:
            self.fields['staff_user'].queryset = (
                User.objects.filter(school=school, is_active=True, role__in=STAFF).order_by('first_name', 'last_name')
                if school is not None else User.objects.none())


class DateRangeFormMixin:
    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get('start_date'), cleaned.get('end_date')
        if start and end and end < start:
            self.add_error('end_date', 'End date must be on or after the start date.')
        return cleaned


class StaffContractForm(SchoolStaffFormMixin, DateRangeFormMixin, forms.ModelForm):
    class Meta:
        model = StaffContract
        fields = ['staff_user', 'contract_type', 'start_date', 'end_date', 'basic_salary', 'status', 'notes', 'contract_document']
        widgets = {
            'staff_user': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'contract_type': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'basic_salary': forms.NumberInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'status': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'notes': forms.Textarea(attrs={'rows': 2, 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
        }

class SalaryStructureForm(SchoolStaffFormMixin, forms.ModelForm):
    class Meta:
        model = SalaryStructure
        fields = ['staff_user', 'basic_salary', 'bank_name', 'account_number', 'tin_number']
        widgets = {
            'staff_user': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'basic_salary': forms.NumberInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'bank_name': forms.TextInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'account_number': forms.TextInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'tin_number': forms.TextInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
        }

class AllowanceDeductionForm(forms.ModelForm):
    class Meta:
        model = AllowanceDeduction
        fields = ['type', 'title', 'amount', 'is_percentage']
        widgets = {
            'type': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'title': forms.TextInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'amount': forms.NumberInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'is_percentage': forms.CheckboxInput(attrs={'class': 'rounded border-slate-300 text-brand-600 focus:ring-brand-500'}),
        }

class PayrollPeriodForm(SchoolFormMixin, DateRangeFormMixin, forms.ModelForm):
    class Meta:
        model = PayrollPeriod
        fields = ['name', 'start_date', 'end_date', 'working_days', 'deduct_absences', 'late_deduction_policy']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm', 'placeholder': 'e.g. Meskerem 2017'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'working_days': forms.NumberInput(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm', 'min': 1, 'max': 31, 'placeholder': '22'}),
            'deduct_absences': forms.CheckboxInput(attrs={'class': 'rounded border-slate-300 text-indigo-600 focus:ring-indigo-500'}),
            'late_deduction_policy': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm bg-white'}),
        }

class StaffPerformanceReviewForm(SchoolStaffFormMixin, forms.ModelForm):
    class Meta:
        model = StaffPerformanceReview
        fields = ['staff_user', 'review_date', 'rating', 'strengths', 'areas_for_improvement', 'goals', 'comments']
        widgets = {
            'staff_user': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'review_date': forms.DateInput(attrs={'type': 'date', 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'rating': forms.Select(attrs={'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'strengths': forms.Textarea(attrs={'rows': 2, 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'areas_for_improvement': forms.Textarea(attrs={'rows': 2, 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'goals': forms.Textarea(attrs={'rows': 2, 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
            'comments': forms.Textarea(attrs={'rows': 2, 'class': 'w-full border border-slate-300 rounded-xl px-3 py-2 text-sm'}),
        }
