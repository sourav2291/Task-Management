# Task Manager

A Django app for creating projects, assigning tasks and tracking progress, with a
MySQL database, a REST API and an admin dashboard.

## Setup (Windows with XAMPP)

1. Start **MySQL** in the XAMPP Control Panel.
2. In PowerShell, from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # then set SECRET_KEY and DB_PASSWORD
C:\xampp\mysql\bin\mysql.exe -u root -e "CREATE DATABASE task_manager CHARACTER SET utf8mb4"
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo      # optional: users alice and bob, password demo-pass-123
python manage.py runserver
```

If MySQL's root user has a password, add `-p` to the `mysql.exe` command.

- App: http://127.0.0.1:8000/
- Admin: http://127.0.0.1:8000/admin/
- API: http://127.0.0.1:8000/api/

## Who can do what

Only the administrator (superuser) can create projects and assign tasks, plus anyone the
administrator allows with **Employees > Edit > Can create projects and assign tasks**. The
administrator can edit every project; others only the projects they own.

| Action | Project owner with permission | Assignee | Other members | Everyone else |
|---|---|---|---|---|
| View the project | yes | yes | yes | no |
| View a task | yes | yes | no | no |
| Change a task's status | yes | yes | no | no |
| Upload PDF or Excel files to a task | yes | yes | no | no |
| Create, edit, delete tasks and the project | yes | no | no | no |

Managers can also view every project and ticket, approve and register employees, and see
analytics. Only an administrator (superuser) can make someone a manager.

## Employees

- `/signup/`: employees register themselves; the account is inactive until approved.
- `/employees/`: managers approve, register, edit and deactivate employees.
- `/analytics/`: tasks, overdue work, completion and on-time rates per employee.

## Task files

Open **Upload file** or **Files** beside a task to add PDF, .xlsx or .xls files (10 MB each).
Anyone who can view the task can download them. The uploader, the project owner with permission
and the administrator can delete them. They are stored in `uploads/`, so back up that folder
together with the database. Deleting a task deletes its files.

## Alert tickets

Every unfinished task and project gets a ticket when it is due tomorrow, due today or overdue.
The assignee or project owner can respond with a reason. It resolves when the work is done or
its due date changes. Tickets are refreshed whenever someone logs in and when work is saved.

Emails, and alerts on days when nobody uses the app, need a schedule. To check every hour, execute this once in PowerShell from this folder:

```powershell
schtasks /Create /TN "Task Manager alerts" /SC HOURLY /TR "'$PWD\run_alerts.bat'"
```

MySQL must be running at that time. Output goes to `alerts.log`. To run it by hand:
`python manage.py send_alerts`.

Emails are printed instead of sent until `EMAIL_HOST` and the other email settings from
`.env.example` are filled in `.env`. Gmail needs `smtp.gmail.com` and an app password.

## Connecting an ERP or website

1. In `/admin/`, open **Connected systems** and add one. Copy the API key; it is shown once.
2. On the Employees page, set each person's **ERP employee ID** so records can be matched.
3. The other system sends the key in an `X-API-Key` header:

```
curl -H "X-API-Key: tm_..." http://127.0.0.1:8000/api/integration/employees/
```

| GET URL | Returns | Filters |
|---|---|---|
| `/api/integration/employees/` | Employees with task counts and rates | `external_id`, `department` |
| `/api/integration/tasks/` | All tasks | `external_id`, `username`, `status`, `updated_since` |
| `/api/integration/tickets/` | Due-date tickets | `external_id`, `status`, `kind` |

Results are paged (20 each); follow `next`. The API is read-only. A key can read every
employee's data, so call it from a server, never from JavaScript in a public page, and use
HTTPS once the app is online. Untick **Is active** to block a system.

## Task API for users

Get a token, then send it as `Authorization: Token <token>`.

| Method | URL | Purpose |
|---|---|---|
| POST | `/api/auth/token/` | Get a token (`username`, `password`) |
| GET, POST | `/api/projects/` | List or create projects |
| GET, PUT, PATCH, DELETE | `/api/projects/<id>/` | One project, including `progress` |
| GET, POST | `/api/tasks/` | List or create tasks |
| GET, PUT, PATCH, DELETE | `/api/tasks/<id>/` | One task |

Task filters: `status` (`todo`, `in_progress`, `done`), `priority` (1 low to 3 high),
`project` (id), `assignee` (username), `search`, `ordering` (`due_date`, `priority`, `created_at`).

## Testing

- Automated tests: `python manage.py test`
- Postman: run `seed_demo`, start the server, import
  `postman/task_manager.postman_collection.json` and run the collection in order.

### Ready-made connection

`python manage.py create_connection ERP` does step 1 from the command line and saves the URL and
key in `connection/connection.env` (ignored by git; treat it like a password). With the server
running, test it with `python connection/sample_client.py`.
