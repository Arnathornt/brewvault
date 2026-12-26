// Extras for the copy list. The page works without them.
const selectAll = document.getElementById("select-all");
const rows = document.querySelectorAll('input[name="row"]');
const count = document.getElementById("selected-count");
const status = document.getElementById("selected-status");

function showCount() {
  const ticked = [...rows].filter((row) => row.checked).length;
  const text = `${ticked} ${ticked === 1 ? "row" : "rows"} selected`;
  count.textContent = text;
  status.textContent = text;
}

selectAll.hidden = false;
selectAll.addEventListener("change", () => {
  for (const row of rows) row.checked = selectAll.checked;
  showCount();
});
for (const row of rows) row.addEventListener("change", showCount);
if ([...rows].some((row) => row.checked)) showCount();
