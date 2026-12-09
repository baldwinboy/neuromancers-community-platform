document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-copy-target]");
  if (!button) {
    return;
  }
  const target = document.querySelector(button.dataset.copyTarget);
  if (!target) {
    return;
  }
  navigator.clipboard.writeText(target.value);
});
