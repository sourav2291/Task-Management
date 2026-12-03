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
& "$env:SystemRoot\System32\schtasks.exe" /Create /TN "Task Manager alerts" /SC HOURLY /TR "'$PWD\run_alerts.bat'"
```

MySQL must be running at that time. Output goes to `alerts.log`. To run it by hand:
`python manage.py send_alerts`.

Emails are printed instead of sent until `EMAIL_HOST` and the other email settings from
`.env.example` are filled in `.env`. Gmail needs `smtp.gmail.com` and an app password.

## WhatsApp messages

Employees who agree get a WhatsApp message when a task is assigned to them, and one for each
due-date alert (sent by the hourly schedule above). It uses Meta's WhatsApp Cloud API and is off
until it is configured. Meta may charge for messages.

1. At https://developers.facebook.com create a Business app and add **WhatsApp**. Copy the
   **Phone number ID** and an access token into `.env` (`WHATSAPP_PHONE_NUMBER_ID`,
   `WHATSAPP_TOKEN`). The token on the setup page is temporary; for daily use create a permanent
   one with a System User that has the `whatsapp_business_messaging` permission.
2. In WhatsApp Manager create two **Utility** templates in **English** (language code `en`), with
   exactly these names, and wait for approval:
   - `task_assigned`: `Hello {{1}}, you have a new task: {{2}}. Due date: {{3}}. Please log in to Task Manager for details.`
   - `task_due_alert`: `Hello {{1}}, reminder about {{2}}. Status: {{3}}. Due date: {{4}}. Please log in to Task Manager to update it.`
3. Restart the server and test: `python manage.py test_whatsapp +919876543210` sends Meta's sample
   message (test number only). Add `--template assigned` or `--template alert` for your own.
4. On the Employees page edit each person: add the phone number and tick **Send task alerts on
   WhatsApp** once they agree. New employees can tick it when they sign up.

10-digit numbers get the `WHATSAPP_COUNTRY_CODE` from `.env`. Never share or commit the token.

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
