// Extras for the copy list. The page works without them.

// A list this long gets a search box.
const SEARCH_FROM = 8;

for (const select of document.querySelectorAll("[data-select]")) {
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

  panel.addEventListener("change", (event) => {
    if (event.target === search) return;
    value.textContent = event.target.closest("label").querySelector(".select-title").textContent;
  });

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
    const radio = event.target === search ? visible()[0]?.querySelector("input") : event.target;
    if (!radio) return;
    if (!radio.checked) radio.click();
    close();
  });

  // Tab leaves the panel open unless we close it.
  select.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !select.contains(event.relatedTarget)) close();
  });
}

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
  };

  selectAll.hidden = false;
  selectAll.addEventListener("change", () => {
    for (const row of rows) row.checked = selectAll.checked;
    showCount();
  });
  for (const row of rows) row.addEventListener("change", showCount);
  if ([...rows].some((row) => row.checked)) showCount();
}
