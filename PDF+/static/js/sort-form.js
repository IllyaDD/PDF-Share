// Сортування книг (partials/sort_form.html): вибір застосовується одразу,
// тож кнопка «Застосувати» потрібна лише без JS.
document.querySelectorAll('[data-sort-form]').forEach((form) => {
  form.querySelector('[data-sort-apply]')?.setAttribute('hidden', '');
  form.querySelector('[data-sort-select]').addEventListener('change', () => form.requestSubmit());
});
