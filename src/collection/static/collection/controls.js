// Extras for the copy list. The page works without them.

// A list this long gets a search box.
const SEARCH_FROM = 8;

// Also used by import.js, for content that arrives later.
function setUpSelects(root) {
  for (const select of root.querySelectorAll("[data-select]")) {
    const value = select.querySelector("button span");
    const panel = select.querySelector("[popover]");
    const search = panel.querySelector('input[type="search"]');
    const options = [...panel.querySelectorAll(".select-option")];
    const visible = () => options.filter((option) => !option.hidden);

    const filter = () => {
      const wanted = search.value.trim().toLowerCase();
      for (const option of options) {
        option.hidden = !option.textContent.toLowerCase().includes(wanted);
      }
    };
    const close = () => panel.hidePopover();

    search.hidden = options.length < SEARCH_FROM;
    search.addEventListener("input", filter);

    const showChoice = () => {
      const chosen = panel.querySelector('input[type="radio"]:checked');
      if (chosen) value.textContent = chosen.closest("label").querySelector(".select-title").textContent;
    };
    panel.addEventListener("change", showChoice);
    // A browser may restore the radios on reload or Back, but not the text of the button.
    window.addEventListener("pageshow", showChoice);

    panel.addEventListener("toggle", (event) => {
      if (event.newState !== "open") return;
      search.value = "";
      filter();
      (search.hidden ? panel.querySelector('input[type="radio"]:checked') : search)?.focus();
    });

    // The arrow keys also send a click, with a count of 0: only a real click closes.
    panel.addEventListener("click", (event) => {
      if (event.detail > 0 && event.target.closest(".select-option")) setTimeout(close);
    });

    panel.addEventListener("keydown", (event) => {
      if (event.target === search && event.key === "ArrowDown") {
        event.preventDefault();
        visible()[0]?.querySelector("input").focus();
      }
      if (event.key !== "Enter") return;
      // Enter would send the whole form.
      event.preventDefault();
      let radio = event.target;
      if (event.target === search) {
        // With nothing typed, Enter only closes. A search never picks "Any set" and the like.
        const match = search.value.trim() && visible().find((option) => !("empty" in option.dataset));
        radio = match ? match.querySelector("input") : null;
      }
      if (radio && !radio.checked) radio.click();
      close();
    });

    // Tab leaves the panel open unless we close it.
    select.addEventListener("focusout", (event) => {
      if (event.relatedTarget && !select.contains(event.relatedTarget)) close();
    });
  }
}

setUpSelects(document);

const selectAll = document.getElementById("select-all");
if (selectAll) {
  const rows = document.querySelectorAll('input[name="row"]');
  const count = document.getElementById("selected-count");
  const status = document.getElementById("selected-status");

  const showCount = () => {
    const ticked = [...rows].filter((row) => row.checked).length;
    const text = `${ticked} ${ticked === 1 ? "row" : "rows"} selected`;
    count.textContent = text;
    status.textContent = text;
    selectAll.checked = ticked > 0 && ticked === rows.length;
    selectAll.indeterminate = ticked > 0 && ticked < rows.length;
  };

  selectAll.hidden = false;
  selectAll.addEventListener("change", () => {
    for (const row of rows) row.checked = selectAll.checked;
    showCount();
  });
  for (const row of rows) row.addEventListener("change", showCount);
  if ([...rows].some((row) => row.checked)) showCount();
}
