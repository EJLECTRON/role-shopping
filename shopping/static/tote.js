document.querySelectorAll(".eye").forEach(button => {
  const input = document.getElementById(button.getAttribute("aria-controls"));
  button.hidden = false;
  button.addEventListener("click", () => {
    const reveal = input.type === "password";
    input.type = reveal ? "text" : "password";
    button.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
  });
});

document.querySelectorAll("[data-confirm]").forEach(form => {
  form.addEventListener("submit", event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

const board = document.querySelector(".board");
if (board) enableAssignments(board);

function enableAssignments(board) {
  const dialog = document.querySelector("#move");
  const assignment = document.querySelector("#assignment");
  const destinations = () => Array.from(assignment.querySelectorAll("button"));
  let drag;
  let suppressClick = false;

  function prepareMove(row) {
    assignment.elements.namedItem("item").value = row.elements.namedItem("item").value;
    for (const button of destinations()) {
      button.disabled = button.value === row.closest(".basket").dataset.assignee;
    }
  }

  board.addEventListener("click", event => {
    if (suppressClick && event.detail) {
      event.preventDefault();
      return;
    }
    const grip = event.target.closest(".grip");
    if (!grip) return;
    prepareMove(grip.form);
    dialog.querySelector("h2").textContent = "Move " + grip.form.querySelector(".check").innerText.replace(/^✓/, "").trim();
    dialog.showModal();
  });

  board.addEventListener("pointerdown", event => {
    if (drag || !event.isPrimary || event.button !== 0) return;
    suppressClick = false;
    const handle = event.target.closest(event.pointerType === "mouse" ? ".grip, .check" : ".grip");
    if (!handle) return;
    handle.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId, row: handle.form,
      startX: event.clientX, startY: event.clientY,
    };
  });

  function highlightTarget() {
    const target = document.elementFromPoint(drag.x, drag.y)?.closest(".basket");
    drag.target?.classList.remove("drop-target");
    drag.target = target?.contains(drag.row) ? null : target;
    drag.target?.classList.add("drop-target");
  }

  // Keep distant shoppers reachable while dragging on short screens.
  function scrollAtEdge() {
    const distance = Math.min(drag.y, innerHeight - drag.y);
    if (distance < 64) {
      window.scrollBy(0, (drag.y < 64 ? -1 : 1) * Math.ceil((64 - distance) / 5));
      highlightTarget();
    }
    drag.frame = requestAnimationFrame(scrollAtEdge);
  }

  // Prevent a drag from starting a fling that swallows the next tap.
  board.addEventListener("touchmove", event => {
    if (drag && event.cancelable) event.preventDefault();
  }, {passive: false});

  board.addEventListener("pointermove", event => {
    if (event.pointerId !== drag?.id) return;
    drag.x = event.clientX;
    drag.y = event.clientY;
    if (!drag.preview) {
      if (Math.hypot(drag.x - drag.startX, drag.y - drag.startY) < 6) return;
      suppressClick = true;
      drag.preview = document.createElement("div");
      drag.preview.className = "drag-preview";
      drag.preview.textContent = drag.row.querySelector(".check").innerText;
      document.body.append(drag.preview);
      drag.row.classList.add("dragging");
      scrollAtEdge();
    }
    drag.preview.style.left = drag.x + "px";
    drag.preview.style.top = drag.y + "px";
    highlightTarget();
  });

  function finish(event) {
    if (!drag || (event && drag.id !== event.pointerId)) return;
    const {row, target, preview, frame} = drag;
    drag = null;
    cancelAnimationFrame(frame);
    preview?.remove();
    row.classList.remove("dragging");
    target?.classList.remove("drop-target");
    if (event?.type === "pointerup" && target) {
      prepareMove(row);
      assignment.requestSubmit(destinations().find(button => button.value === target.dataset.assignee));
    }
  }

  board.addEventListener("pointerup", finish);
  board.addEventListener("lostpointercapture", finish);
  board.addEventListener("pointercancel", finish);
  window.addEventListener("blur", () => finish());
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") finish();
  });
}
