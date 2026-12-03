from django.urls import path

from . import api

urlpatterns = [
    path("employees/", api.EmployeeStatsView.as_view(), name="integration_employees"),
    path("tasks/", api.TaskExportView.as_view(), name="integration_tasks"),
    path("tickets/", api.TicketExportView.as_view(), name="integration_tickets"),
]
