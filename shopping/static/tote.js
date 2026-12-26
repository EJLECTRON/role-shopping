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
  const choices = assignment.querySelector(".destinations");
  let drag;
  let suppressClick = false;

  function label(row) {
    return row.matches(".sublist") ? row.querySelector(".sublist-title").textContent :
      row.querySelector(".edit").dataset.name;
  }

  function canMove(row, target) {
    if (!target || row.parentElement.closest(".sublist, .basket") === target) return false;
    return row.matches(".item") || target.matches(".basket");
  }

  // Build choices from the current board so new, renamed and moved sublists
  // are available immediately. Drag and tap use the same destination rules.
  function prepareMove(row) {
    const grouped = row.matches(".sublist");
    assignment.querySelector("[name=action]").value = grouped ? "move-sublist" : "move";
    const source = assignment.querySelector("[name=item], [name=source]");
    source.name = grouped ? "source" : "item";
    source.value = grouped ? row.dataset.sublist : row.elements.namedItem("item").value;
    choices.replaceChildren();
    const buttons = new Map();
    for (const target of board.querySelectorAll(grouped ? ".basket" : ".basket, .sublist")) {
      const button = document.createElement("button");
      const username = target.closest(".basket").dataset.assignee;
      const person = username ? "@" + username + (username === board.dataset.viewer ? " (you)" : "") : "Unassigned";
      if (target.matches(".sublist")) {
        button.name = "sublist";
        button.value = target.dataset.sublist;
        button.textContent = label(target);
        button.setAttribute("aria-label", person + " / " + label(target));
      } else {
        button.name = "assignee";
        button.value = username;
        button.textContent = person;
      }
      button.disabled = !canMove(row, target);
      choices.append(button);
      buttons.set(target, button);
    }
    return buttons;
  }

  board.addEventListener("click", event => {
    if (suppressClick && event.detail) {
      event.preventDefault();
      return;
    }
    const grip = event.target.closest(".grip");
    if (!grip) return;
    event.preventDefault();
    const row = grip.closest(".item, .sublist");
    prepareMove(row);
    dialog.querySelector("h2").textContent = "Move " + label(row);
    dialog.showModal();
  });

  board.addEventListener("pointerdown", event => {
    if (drag || !event.isPrimary || event.button !== 0) return;
    suppressClick = false;
    const handle = event.target.closest(event.pointerType === "mouse" ? ".grip, .check" : ".grip");
    if (!handle) return;
    handle.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId, row: handle.closest(".item, .sublist"),
      startX: event.clientX, startY: event.clientY,
    };
  });

  function highlightTarget() {
    const target = document.elementFromPoint(drag.x, drag.y)?.closest(".sublist, .basket");
    drag.target?.classList.remove("drop-target");
    drag.target = canMove(drag.row, target) ? target : null;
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
      drag.preview.textContent = label(drag.row);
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
      const button = prepareMove(row).get(target);
      if (button && !button.disabled) assignment.requestSubmit(button);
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
