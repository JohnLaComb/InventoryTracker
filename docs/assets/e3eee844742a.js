
    // Ignore a second submit of the same form, so a double-click cannot record a movement twice.
    document.addEventListener("submit", function (event) {
        var form = event.target;
        if (event.defaultPrevented || form.method !== "post") return;
        if (form.dataset.submitting) {
            event.preventDefault();
            return;
        }
        form.dataset.submitting = "true";
    });
    window.addEventListener("pageshow", function () {
        document.querySelectorAll("form[data-submitting]").forEach(function (form) {
            delete form.dataset.submitting;
        });
    });
