"""Sample client: reads employees, tasks and tickets from Task Manager.

Needs only Python. Keep connection.env next to this file, then run:
    python sample_client.py
"""
import json
import urllib.request
from pathlib import Path

lines = (Path(__file__).parent / "connection.env").read_text().split()
config = dict(line.split("=", 1) for line in lines)


def fetch_all(resource):
    """Return every record of a resource, following the pages."""
    url = f"{config['TASK_MANAGER_URL']}/api/integration/{resource}/"
    records = []
    while url:
        request = urllib.request.Request(url, headers={"X-API-Key": config["TASK_MANAGER_KEY"]})
        with urllib.request.urlopen(request, timeout=30) as response:
            page = json.load(response)
        records += page["results"]
        url = page["next"]
    return records


if __name__ == "__main__":
    for employee in fetch_all("employees"):
        print(
            f"{employee['employee_code']} {employee['name'] or employee['username']}: "
            f"{employee['total_tasks']} tasks, {employee['done_tasks']} done, "
            f"{employee['overdue_tasks']} overdue"
        )
    print("Tasks:", len(fetch_all("tasks")))
    print("Tickets:", len(fetch_all("tickets")))
