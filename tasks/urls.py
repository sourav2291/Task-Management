from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("projects/new/", views.project_create, name="project_create"),
    path("projects/<int:pk>/", views.project_detail, name="project_detail"),
    path("projects/<int:pk>/edit/", views.project_edit, name="project_edit"),
    path("projects/<int:pk>/delete/", views.project_delete, name="project_delete"),
    path("projects/<int:project_pk>/tasks/new/", views.task_create, name="task_create"),
    path("tasks/", views.task_list, name="task_list"),
    path("tasks/assign/", views.task_assign, name="task_assign"),
    path("tasks/<int:pk>/edit/", views.task_edit, name="task_edit"),
    path("tasks/<int:pk>/delete/", views.task_delete, name="task_delete"),
    path("tasks/<int:pk>/status/", views.task_status, name="task_status"),
    path("tasks/<int:pk>/files/", views.task_files, name="task_files"),
    path("files/<int:pk>/", views.task_file_download, name="task_file_download"),
    path("files/<int:pk>/delete/", views.task_file_delete, name="task_file_delete"),
    path("tickets/", views.ticket_list, name="ticket_list"),
    path("tickets/<int:pk>/respond/", views.ticket_respond, name="ticket_respond"),
]
