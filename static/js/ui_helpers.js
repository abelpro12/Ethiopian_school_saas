/* Small page-wide repairs shared by every page. Load it in <head> without defer. */
(function () {
    // A photo whose file is missing shows a neutral picture icon instead of the browser's broken-image mark.
    document.addEventListener('error', function (e) {
        const img = e.target;
        if (!img || img.tagName !== 'IMG' || img.dataset.fallback || !img.getAttribute('src')) return;
        img.dataset.fallback = '1';
        img.src = 'data:image/svg+xml,' + encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#e2e8f0"/>' +
            '<circle cx="32" cy="25" r="10" fill="#94a3b8"/><path d="M12 56c2-12 10-18 20-18s18 6 20 18z" fill="#94a3b8"/></svg>');
    }, true);

    // Connect each visible label to the field beside it, so clicking the label focuses the field
    // and screen readers announce its name.
    let count = 0;
    function linkLabels(root) {
        root.querySelectorAll('label:not([for])').forEach(function (label) {
            if (label.querySelector('input, select, textarea')) return;
            const fields = label.parentElement.querySelectorAll('input:not([type=hidden]), select, textarea');
            const own = Array.from(fields).filter(function (f) { return !f.closest('.eth-datepicker-popover'); });
            if (own.length !== 1 || label.parentElement.querySelectorAll('label').length !== 1) return;
            if (!own[0].id) own[0].id = 'field-auto-' + (++count);
            label.htmlFor = own[0].id;
        });
    }

    // Fields without a visible label take their name from the label just before them, the table heading,
    // or (for filters such as "All Grades") their first option.
    function nameFields(root) {
        root.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea').forEach(function (f) {
            if ((f.labels && f.labels.length) || f.title || f.placeholder ||
                f.getAttribute('aria-label') || f.getAttribute('aria-labelledby')) return;
            const box = f.closest('div, td');
            const label = f.previousElementSibling || (box && box.previousElementSibling);
            const cell = f.closest('td');
            const head = cell && cell.closest('table').querySelector('thead tr');
            let name = label && label.tagName === 'LABEL' ? label.textContent : '';
            if (!name && head && head.cells[cell.cellIndex]) name = head.cells[cell.cellIndex].textContent;
            if (!name.trim() && f.type === 'checkbox') name = 'Select';
            if (!name.trim() && f.options && f.options[0]) name = f.options[0].textContent;
            if (!name.trim()) name = (f.name || '').replace(/^form-\d+-/, '').replace(/[_-]+/g, ' ');
            name = name.replace(/\s+/g, ' ').replace(/[*:]\s*$/, '').trim();
            if (name) f.setAttribute('aria-label', name);
        });
    }

    window.linkLabels = linkLabels;
    document.addEventListener('DOMContentLoaded', function () { linkLabels(document); nameFields(document); });
})();
