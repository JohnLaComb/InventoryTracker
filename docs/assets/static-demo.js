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
        box.timer = setTimeout(function () { box.hidden = true; }, 3500);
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

    var message = "This is a read-only preview, so nothing is saved.";

    document.addEventListener("submit", function (event) {
        event.preventDefault();
        event.stopPropagation();
        var template = event.target.querySelector("input[name=template]");
        if (template) {
            window.location.href = demo.root + demo.datasets[template.value] + "/index.html";
        } else {
            notice(message);
        }
    }, true);

    document.addEventListener("click", function (event) {
        if (event.target.closest("[data-preview]")) {
            event.preventDefault();
            notice(message);
        }
    });
})();
