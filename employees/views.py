from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .analytics import employee_stats, rates
from .forms import EmployeeForm, RegistrationForm
from .models import Employee, can_manage, is_manager


def manager_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_manager(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def get_managed_employee(user, pk):
    employee = get_object_or_404(Employee.objects.select_related("user"), pk=pk)
    if not can_manage(user, employee):
        raise PermissionDenied
    return employee


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.register(active=False)
        messages.success(
            request, "Registration received. You can log in once a manager approves it."
        )
        return redirect("login")
    return render(request, "registration/signup.html", {"form": form})


@manager_required
def employee_list(request):
    employees = list(Employee.objects.select_related("user"))
    for employee in employees:
        employee.manageable = can_manage(request.user, employee)
    employees.sort(key=lambda e: e.status != "Pending approval")  # pending first
    return render(request, "employees/list.html", {"employees": employees})


@manager_required
def employee_create(request):
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.register(active=True)
        messages.success(request, f"{user.get_full_name()} registered.")
        return redirect("employee_list")
    return render(
        request,
        "tasks/form.html",
        {"form": form, "title": "Register employee", "cancel_url": reverse("employee_list")},
    )


@manager_required
def employee_edit(request, pk):
    employee = get_managed_employee(request.user, pk)
    form = EmployeeForm(request.POST or None, instance=employee, editor=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Employee updated.")
        return redirect("employee_list")
    return render(
        request,
        "tasks/form.html",
        {"form": form, "title": f"Edit {employee}", "cancel_url": reverse("employee_list")},
    )


@manager_required
@require_POST
def employee_set_active(request, pk):
    """Approve, reactivate or deactivate an account."""
    employee = get_managed_employee(request.user, pk)
    active = request.POST.get("active") == "1"
    employee.user.is_active = active
    employee.user.save(update_fields=["is_active"])
    if active and not employee.approved_at:
        employee.approved_at = timezone.now()
        employee.save(update_fields=["approved_at"])
    messages.success(request, f"{employee} is now {employee.status.lower()}.")
    return redirect("employee_list")


@manager_required
def analytics(request):
    rows = [{"user": user, **rates(user)} for user in employee_stats()]
    return render(request, "employees/analytics.html", {"rows": rows})
