document.documentElement.classList.add("js");

document.addEventListener("DOMContentLoaded", () => {
  // Reminder of open tasks, present on the first page after login.
  document.querySelector("dialog.reminder")?.showModal();

  // Show the Save button of a status form only after its value changes.
  document.querySelectorAll(".status-form").forEach((form) => {
    const initial = form.status.value;
    form.status.addEventListener("change", () => {
      form.classList.toggle("changed", form.status.value !== initial);
    });
  });

  // Filter table rows while typing.
  document.querySelectorAll("[data-filter]").forEach((input) => {
    const rows = document.querySelectorAll(`#${input.dataset.filter} tbody tr`);
    input.addEventListener("input", () => {
      const text = input.value.trim().toLowerCase();
      rows.forEach((row) => {
        row.hidden = !row.textContent.toLowerCase().includes(text);
      });
    });
  });

  // Drag a task to another column. The status menu does the same by keyboard or touch.
  let dragged = null;
  document.querySelectorAll(".task[draggable=true]").forEach((card) => {
    card.addEventListener("dragstart", (event) => {
      dragged = card;
      event.dataTransfer.setData("text/plain", "");
      event.dataTransfer.effectAllowed = "move";
      card.classList.add("dragging");
    });
    card.addEventListener("dragend", () => {
      dragged = null;
      card.classList.remove("dragging");
    });
  });
  document.querySelectorAll(".column").forEach((column) => {
    column.addEventListener("dragover", (event) => {
      if (!dragged) return;
      event.preventDefault();
      column.classList.add("drop");
    });
    column.addEventListener("dragleave", (event) => {
      if (!column.contains(event.relatedTarget)) column.classList.remove("drop");
    });
    column.addEventListener("drop", (event) => {
      column.classList.remove("drop");
      if (!dragged) return;
      event.preventDefault();
      if (dragged.closest(".column") === column) return;
      const form = dragged.querySelector(".status-form");
      form.status.value = column.dataset.status;
      form.submit();
    });
  });
});
