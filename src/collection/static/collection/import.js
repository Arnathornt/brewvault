// Keeps the chosen file between the preview and the import (ADR 0013: the server keeps no file).
// Without this script the page works, and the file has to be chosen again.

const main = document.querySelector("main");

main.addEventListener("submit", async (event) => {
  const form = event.target.closest("form[data-import]");
  if (!form) return;
  event.preventDefault();
  const button = form.querySelector('button[type="submit"]');
  const input = form.querySelector('input[type="file"]');
  button.disabled = true;

  let content;
  try {
    const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    content = page.querySelector("main");
  } catch {
    content = null;
  }
  // Something unexpected: send it the normal way, so the browser shows what happened.
  if (!content?.querySelector("form[data-import]")) {
    form.submit();
    return;
  }

  // The same input goes into the new form, so it still has the file. After an import it starts empty.
  if (!content.querySelector("[data-result]")) {
    content.querySelector('form[data-import] input[type="file"]').replaceWith(input);
  }
  main.replaceChildren(...content.childNodes);
  setUpSelects(main);
  main.querySelector("[data-focus]")?.focus();
});

// Choosing a location takes away the suggested name, so that only one destination shows.
main.addEventListener("change", (event) => {
  if (!event.target.matches('input[type="radio"][name$="-location"]') || !event.target.value) return;
  const name = main.querySelector(`input[name="${event.target.name.replace(/location$/, "new_location")}"]`);
  if (name.value === name.defaultValue) name.value = "";
});

document.querySelector("form[data-import] noscript")?.remove();
