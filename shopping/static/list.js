// Enhance list forms only. Links and actions that leave the list still navigate.
(() => {
  const workspace = document.querySelector(".workspace");
  const board = workspace.querySelector(".board");
  const unassigned = board.firstElementChild;
  const assignment = document.querySelector("#assignment");
  const alert = workspace.querySelector(".save-error");
  alert.querySelector("button").onclick = () => alert.hidden = true;

  const basketFor = username => Array.from(board.children).find(
    basket => basket.dataset.assignee === username
  );

  const foldAll = document.querySelector("#fold-all");
  const foldKey = `tote:folded:${board.dataset.viewer}:${location.pathname}`;
  try {
    const folded = new Set(JSON.parse(localStorage.getItem(foldKey) || "[]"));
    for (const basket of board.children) {
      if (folded.has(basket.dataset.assignee) && !basket.querySelector("[autofocus], :target")) {
        basket.open = false;
      }
    }
  } catch {
    // Folding still works when browser storage is unavailable.
  }

  function updateFolds() {
    const closed = Array.from(board.children).filter(basket => !basket.open);
    foldAll.textContent = closed.length === board.childElementCount ? "Expand all" : "Collapse all";
    try {
      if (closed.length) {
        localStorage.setItem(foldKey, JSON.stringify(closed.map(basket => basket.dataset.assignee)));
      } else {
        localStorage.removeItem(foldKey);
      }
    } catch {
      // Keep the current view even if preferences cannot be saved.
    }
  }

  foldAll.hidden = false;
  foldAll.addEventListener("click", () => {
    const expand = !board.querySelector("[open]");
    for (const basket of board.children) basket.open = expand;
  });
  board.addEventListener("toggle", updateFolds, true);
  updateFolds();

  function updateProgress() {
    const total = board.querySelectorAll(".item").length;
    const bought = board.querySelectorAll(".item.done").length;
    workspace.querySelector(".meta span").textContent = `${bought} of ${total} bought`;
    return total;
  }

  function updateCounts() {
    const total = updateProgress();
    for (const basket of board.children) {
      basket.querySelector(".count").textContent = basket.querySelectorAll(".item").length;
    }
    unassigned.querySelector(".drop-hint").textContent = total ?
      "Drop here to unassign" : "Add your first item above";
    const memberCount = workspace.querySelector(".member-count");
    const count = workspace.querySelectorAll(".member").length;
    if (memberCount) memberCount.textContent = count ? `(${count})` : "";
  }

  function tick(row, bought) {
    const control = row.querySelector(".check");
    row.classList.toggle("done", bought);
    control.value = bought ? "restore" : "buy";
    control.setAttribute("aria-checked", String(bought));
    control.querySelector("span").textContent = bought ? "✓" : "";
    updateProgress();
  }

  board.addEventListener("click", event => {
    const edit = event.target.closest(".edit");
    const cancel = event.target.closest(".cancel");
    if (!edit && !cancel) return;
    event.preventDefault();
    const row = event.target.closest(".item");
    if (row.hasAttribute("aria-busy")) return;
    if (edit) {
      row.classList.add("editing");
      const editor = document.querySelector("#item-editor").content.cloneNode(true);
      const input = editor.querySelector("input");
      input.value = edit.dataset.name;
      row.prepend(editor);
      input.focus({preventScroll: true});
      input.select();
    } else {
      row.querySelectorAll('input[name=name], .primary, .cancel').forEach(el => el.remove());
      row.classList.remove("editing");
      row.querySelector(".edit").focus({preventScroll: true});
    }
  });

  function applyChange(action, form, data, result) {
    switch (action) {
      case "add":
        unassigned.insertAdjacentHTML("beforeend", result.html);
        break;
      case "edit":
        form.outerHTML = result.html;
        break;
      case "remove":
        form.remove();
        break;
      case "move":
        basketFor(data.get("assignee")).append(document.getElementById("item-" + data.get("item")));
        break;
      case "rename":
        workspace.querySelector("h1").textContent = result.name;
        document.title = result.name + " · Tote";
        break;
      case "share": {
        if (basketFor(result.username)) break;
        workspace.querySelector(".sharing").insertAdjacentHTML("beforeend", result.member);
        board.insertAdjacentHTML("beforeend", result.basket);
        const choice = document.createElement("button");
        choice.name = "assignee";
        choice.value = result.username;
        choice.textContent = "@" + result.username;
        assignment.append(choice);
        updateFolds();
        break;
      }
      case "revoke": {
        const basket = basketFor(data.get("username"));
        unassigned.append(...basket.querySelectorAll(".item"));
        basket.remove();
        updateFolds();
        form.remove();
        for (const button of assignment.querySelectorAll("button")) {
          if (button.value === data.get("username")) button.remove();
        }
        break;
      }
    }
    updateCounts();
  }

  async function save(url, data) {
    const response = await fetch(url, {
      method: "POST", body: data, headers: {Accept: "application/json"}, keepalive: true,
    });
    if (response.redirected || response.status === 403) {
      throw new Error("Your session may have expired. Refresh and sign in again.");
    }
    if (response.status === 404) {
      throw new Error("This list or item is no longer available. Refresh to see the latest list.");
    }
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Couldn’t confirm the change. Refresh to check the list.");
    }
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Couldn’t save. Try again.");
    return result;
  }

  // Send writes in tap order. A late response must never undo a newer tap.
  let queue = Promise.resolve();
  const checks = new WeakMap();
  workspace.addEventListener("submit", event => {
    const form = event.target;
    if (event.defaultPrevented || form.method !== "post" || form.hasAttribute("data-confirm")) return;
    const data = new FormData(form);
    const button = event.submitter;
    if (button?.name) data.set(button.name, button.value);
    const action = data.get("action");
    if (!action) return;
    event.preventDefault();
    if (form.hasAttribute("aria-busy")) return;
    const url = form.getAttribute("action") || location.pathname;
    const input = form.querySelector("input:not([type=hidden])");
    const toggle = action === "buy" || action === "restore";
    if (toggle) {
      if (!checks.has(form)) checks.set(form, {saved: form.classList.contains("done"), pending: 0});
      checks.get(form).pending++;
      tick(form, action === "buy");
    } else if (action === "move") {
      document.querySelector("#move").close();
    } else {
      form.setAttribute("aria-busy", "true");
      if (action === "edit") input.readOnly = true;
    }
    alert.hidden = true;
    queue = queue.then(async () => {
      try {
        const result = await save(url, data);
        if (toggle) {
          checks.get(form).saved = action === "buy";
        } else {
          applyChange(action, form, data, result);
          if (input && input.value === data.get(input.name)) {
            if (action === "add" || action === "share") input.value = "";
            if (action === "rename") input.value = result.name;
          }
        }
      } catch (error) {
        alert.querySelector("span").textContent = error instanceof TypeError ?
          "Couldn’t confirm the change. Check your connection and refresh." : error.message;
        alert.hidden = false;
      } finally {
        if (toggle) {
          const state = checks.get(form);
          if (--state.pending === 0 && form.classList.contains("done") !== state.saved) {
            tick(form, state.saved);
          }
        } else {
          form.removeAttribute("aria-busy");
          if (input) input.readOnly = false;
        }
      }
    });
  });
})();
