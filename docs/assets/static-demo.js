(function () {
    var demo = window.STATIC_DEMO;

    function notice(text) {
        var box = document.getElementById("static-notice");
        if (!box) {
            box = document.createElement("div");
            box.id = "static-notice";
            box.setAttribute("role", "status");
            box.style.cssText = "position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:100000;" +
                "background:#0f172a;color:#fff;padding:12px 18px;border-radius:8px;font-size:14px;" +
                "max-width:90vw;box-shadow:0 10px 15px rgba(0,0,0,.25)";
            document.body.appendChild(box);
        }
        box.textContent = text;
        box.hidden = false;
        clearTimeout(box.timer);
        box.timer = setTimeout(function () { box.hidden = true; }, 4500);
    }

    var realFetch = window.fetch;
    window.fetch = function (url, options) {
        if (String(url).indexOf("tutorial/") === -1) return realFetch.apply(this, arguments);
        var reply = { success: true };
        if (String(url).indexOf("status/") !== -1) {
            reply = Object.assign({}, demo.tutorial);
            reply.status = sessionStorage.getItem("tutorialStatus") || "not_started";
            reply.current_step = Number(sessionStorage.getItem("tutorialStep") || 1);
        } else if (String(url).indexOf("update/") !== -1) {
            var sent = JSON.parse(options.body);
            sessionStorage.setItem("tutorialStatus", sent.action === "step" ? "in_progress" : "completed");
            sessionStorage.setItem("tutorialStep", sent.action === "step" ? sent.step : 1);
        } else {
            sessionStorage.setItem("tutorialStatus", "in_progress");
            sessionStorage.setItem("tutorialStep", 1);
        }
        return Promise.resolve(new Response(JSON.stringify(reply)));
    };

    // Bring the rows from the other saved pages of a list onto this one.
    async function loadAllRows(body) {
        for (var n = 2; ; n++) {
            var address = new URL("page-" + n + "/index.html", location.href.split("?")[0]);
            try {
                var response = await realFetch(address);
                if (!response.ok) return;
                var page = new DOMParser().parseFromString(await response.text(), "text/html");
                page.querySelectorAll("main table tbody tr").forEach(function (row) {
                    row.querySelectorAll("a[href]").forEach(function (link) {
                        var href = link.getAttribute("href");
                        if (href !== "#") link.setAttribute("href", new URL(href, address).href);
                    });
                    body.appendChild(document.importNode(row, true));
                });
            } catch (error) {
                return;
            }
        }
    }

    function text(element) {
        return element.textContent.replace(/\s+/g, " ").trim().toLowerCase();
    }

    // Apply the search, filters and sort order in the address bar to the table.
    async function applyQuery() {
        var query = new URLSearchParams(location.search);
        if (![...query.values()].some(Boolean)) return;

        var skipped = [];
        var form = document.querySelector("main form[method=get]");
        if (form) {
            [...form.elements].forEach(function (field) {
                if (!field.name || !query.has(field.name)) return;
                if (field.type === "checkbox") field.checked = true;
                else field.value = query.get(field.name);
            });
        }

        var body = document.querySelector("main table tbody");
        if (!body) return notice("Filtering this page needs the full app.");
        await loadAllRows(body);
        var rows = [...body.rows];

        query.forEach(function (value, name) {
            if (!value || name === "sort" || name === "dir" || name === "page") return;
            var field = form && form.elements[name];
            var wanted = null;
            if (field && field.tagName === "SELECT" && field.selectedIndex >= 0) {
                wanted = text(field.options[field.selectedIndex]).split(" (")[0];
                if (!rows.some(function (row) { return text(row).includes(wanted); })) wanted = null;
            } else if (field && (field.type === "text" || field.type === "search")) {
                wanted = value.trim().toLowerCase();
            }
            if (wanted === null) return skipped.push(name.replace(/_/g, " "));
            rows = rows.filter(function (row) {
                var match = text(row).includes(wanted);
                if (!match) row.remove();
                return match;
            });
        });

        var column = -1;
        document.querySelectorAll("main table th a[href]").forEach(function (link) {
            var target = new URLSearchParams(link.getAttribute("href").split("?")[1] || "");
            if (!query.get("sort") || target.get("sort") !== query.get("sort")) return;
            column = link.closest("th").cellIndex;
            target.set("dir", query.get("dir") === "desc" ? "asc" : "desc");
            link.setAttribute("href", "?" + target.toString());
        });
        if (column >= 0) {
            var direction = query.get("dir") === "desc" ? -1 : 1;
            rows.filter(function (row) { return row.cells[column]; }).sort(function (a, b) {
                return direction * text(a.cells[column]).localeCompare(text(b.cells[column]), undefined, { numeric: true });
            }).forEach(function (row) { body.appendChild(row); });
        }

        document.querySelectorAll("main a[href*='page-']").forEach(function (link) {
            if (!body.contains(link)) link.hidden = true;
        });
        if (skipped.length) notice("This preview cannot filter by " + skipped.join(", ") + ".");
        else if (!rows.length) notice("No matching records.");
    }

    document.addEventListener("DOMContentLoaded", applyQuery);

    document.addEventListener("submit", function (event) {
        if (event.defaultPrevented) return;  // A confirmation popup was cancelled.
        event.preventDefault();
        var form = event.target;
        var role = event.submitter && event.submitter.name === "role" ? event.submitter.value : null;
        var template = form.querySelector("input[name=template]");
        if (role) {
            sessionStorage.removeItem("tutorialStatus");
            sessionStorage.removeItem("tutorialStep");
            location.href = demo.roles[role];
        } else if (template) {
            location.href = demo.datasets[template.value];
        } else if (form.getAttribute("method").toLowerCase() === "get") {
            location.search = new URLSearchParams(new FormData(form)).toString();
        } else {
            form.reset();
            notice("Submitted. This is a preview, so nothing was saved.");
        }
    });

    document.addEventListener("click", function (event) {
        if (event.target.closest("[data-preview]")) {
            event.preventDefault();
            notice("This needs the full app.");
        }
    });
})();
