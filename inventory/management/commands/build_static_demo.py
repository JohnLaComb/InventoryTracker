"""
Saves the demo as static files that can be hosted on GitHub Pages.

Runs entirely on temporary databases filled with generated sample data, so
nothing from the real databases can end up in the published files.
"""
import hashlib
import html
import json
import posixpath
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.test import Client

# Template key -> folder name. The empty key is the original demo data.
DATASETS = {
    "": "",
    "general_business": "general-business",
    "grocery_store": "grocery-store",
    "it_equipment": "it-equipment",
    "office_supplies": "office-supplies",
    "empty": "empty",
}
# Role -> folder name. Administrator is the default, so it sits at the top.
ROLES = {"administrator": "", "staff": "staff", "viewer": "viewer"}
SKIP = re.compile(r"/(switch-role|reset|export|tutorial|import/csv/template)/")

# Stands in for the server: switches roles, searches and sorts in the browser,
# and accepts forms without saving them.
SHIM = r"""(function () {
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
"""


def file_for(url):
    """Map a demo URL to its path inside one dataset folder."""
    parts = urlsplit(url)
    folder = parts.path[len("/demo/"):]
    page = parse_qs(parts.query).get("page")
    if page:
        folder += f"page-{page[0]}/"
    return folder + "index.html"


def wanted(url):
    parts = urlsplit(url)
    if not parts.path.startswith("/demo/") or SKIP.search(parts.path):
        return False
    # Pagination is the only query string with a saved page; searches need a server.
    return not parts.query or re.fullmatch(r"page=\d+", parts.query) is not None


class Command(BaseCommand):
    help = "Build a read-only static copy of the demo."

    def add_arguments(self, parser):
        parser.add_argument("--output", default=str(settings.BASE_DIR.parent / "inventory-demo-site"))

    def handle(self, *args, **options):
        output = Path(options["output"]).resolve()
        if output.exists() and any(output.iterdir()) and not (output / ".nojekyll").exists():
            raise CommandError(f"{output} is not empty and was not built by this command.")

        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            connections.close_all()
            original = {alias: connections[alias].settings_dict["NAME"] for alias in ("default", "demo")}
            try:
                for alias in original:
                    connections[alias].settings_dict["NAME"] = temp / f"{alias}.sqlite3"
                    call_command("migrate", database=alias, verbosity=0)
                call_command("load_demo_data", no_baseline=True, stdout=(temp / "load.log").open("w"))
                connections.close_all()
                shutil.copy2(temp / "demo.sqlite3", temp / "sample.sqlite3")

                # Clear the previous build, keeping any Git folder.
                output.mkdir(parents=True, exist_ok=True)
                for child in output.iterdir():
                    if child.name != ".git":
                        shutil.rmtree(child) if child.is_dir() else child.unlink()
                (output / ".nojekyll").write_text("")
                (output / "assets").mkdir()
                (output / "assets" / "static-demo.js").write_text(SHIM, encoding="utf-8")

                sites = {}
                for role, role_folder in ROLES.items():
                    for template, folder in DATASETS.items():
                        connections.close_all()
                        shutil.copy2(temp / "sample.sqlite3", temp / "demo.sqlite3")
                        base = posixpath.join(role_folder, folder).rstrip("/")
                        sites[role, template] = (base, *self.render(role, template))
                        self.stdout.write(f"{base or 'top level'}: {len(sites[role, template][1])} pages")

                for (role, template), (base, pages, tutorial) in sites.items():
                    for url, body in pages.items():
                        path = posixpath.join(base, file_for(url))
                        destination = output / path
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_text(
                            self.rewrite(body, url, role, template, sites, path, output), encoding="utf-8"
                        )
            finally:
                connections.close_all()
                for alias, name in original.items():
                    connections[alias].settings_dict["NAME"] = name

        self.stdout.write(self.style.SUCCESS(f"Static demo built in {output}"))

    def render(self, role, template):
        client = Client()
        client.get("/demo/")
        if template:
            client.post("/demo/starter-templates/", {"template": template})
            client.get("/demo/")  # Consume the success message.
        client.post("/demo/switch-role/", {"role": role})
        client.get("/demo/")
        tutorial = client.get("/demo/tutorial/status/").json()

        queue, pages = ["/demo/", "/demo/starter-templates/"], {}
        seen = set(queue)
        while queue:
            url = queue.pop(0)
            response = client.get(url)
            if response.status_code != 200 or "text/html" not in response["Content-Type"]:
                continue
            body = response.content.decode("utf-8")
            pages[url] = body
            for link in re.findall(r'href="([^"]*)"', body):
                link = html.unescape(link)
                if not link.startswith(("/", "?")):
                    continue
                target = urljoin(url, link).split("#")[0]
                if wanted(target) and target not in seen:
                    seen.add(target)
                    queue.append(target)

        return pages, tutorial

    def rewrite(self, body, url, role, template, sites, path, output):
        base, pages, tutorial = sites[role, template]
        here = posixpath.dirname(path) or "."

        def relative(path):
            return posixpath.relpath(path, here)

        def link(match):
            attribute, value = match.group(1), html.unescape(match.group(2))
            if not value.startswith(("/", "?")):
                return match.group(0)
            target, _, anchor = urljoin(url, value).partition("#")
            if urlsplit(target).path == "/demo/reset/":
                return f'{attribute}="{relative("index.html")}"'
            query = urlsplit(target).query
            if query and not re.fullmatch(r"page=[0-9]+", query):
                # Searching and sorting happen in the browser, on the unfiltered page.
                plain = target.split("?")[0]
                if value.startswith("?") and re.search(r"page-[0-9]+/", path):
                    return match.group(0)
                if plain in pages:
                    found = relative(posixpath.join(base, file_for(plain)))
                    return f'{attribute}="{found}?{html.escape(query)}"'
            if target in pages:
                suffix = f"#{anchor}" if anchor else ""
                return f'{attribute}="{relative(posixpath.join(base, file_for(target)))}{suffix}"'
            return f'action="#"' if attribute == "action" else f'{attribute}="#" data-preview'

        def asset(match):
            tag, code = match.group(1), match.group(2)
            extension = "css" if tag == "style" else "js"
            name = f"{hashlib.sha1(code.encode()).hexdigest()[:12]}.{extension}"
            (output / "assets" / name).write_text(code, encoding="utf-8")
            if tag == "style":
                return f'<link rel="stylesheet" href="{relative("assets/" + name)}">'
            return f'<script src="{relative("assets/" + name)}"></script>'

        body = re.sub(r'<input type="hidden" name="csrfmiddlewaretoken"[^>]*>', "", body)
        body = re.sub(r"<(style|script)>(.*?)</\1>", asset, body, flags=re.S)
        body = re.sub(r'\b(href|action)="([^"]*)"', link, body)

        def counterpart(other_role):
            other_base, other_pages, _ = sites[other_role, template]
            target = url if url in other_pages else "/demo/"
            return relative(posixpath.join(other_base, file_for(target)))

        config = json.dumps({
            "roles": {name: counterpart(name) for name in ROLES},
            "datasets": {
                key: relative(posixpath.join(sites[role, key][0], "index.html")) for key in DATASETS if key
            },
            "tutorial": tutorial,
        }).replace("<", "\\u003c")
        head = (
            f"<head>\n    <script>window.STATIC_DEMO = {config};</script>\n"
            f'    <script src="{relative("assets/static-demo.js")}"></script>'
        )
        return body.replace("<head>", head, 1)
