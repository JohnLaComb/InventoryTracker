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
SKIP = re.compile(r"/(switch-role|reset|export|tutorial|import/csv/template)/")

# Stands in for the server: keeps tutorial progress in the browser and explains
# that nothing can be saved.
SHIM = """(function () {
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

                for template, folder in DATASETS.items():
                    connections.close_all()
                    shutil.copy2(temp / "sample.sqlite3", temp / "demo.sqlite3")
                    count = self.build(template, folder, output)
                    self.stdout.write(f"{folder or 'original demo'}: {count} pages")
            finally:
                connections.close_all()
                for alias, name in original.items():
                    connections[alias].settings_dict["NAME"] = name

        self.stdout.write(self.style.SUCCESS(f"Static demo built in {output}"))

    def build(self, template, folder, output):
        client = Client()
        client.get("/demo/")
        if template:
            client.post("/demo/starter-templates/", {"template": template})
            client.get("/demo/")  # Consume the success message.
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

        for url, body in pages.items():
            path = posixpath.join(folder, file_for(url))
            here = posixpath.dirname(path) or "."
            destination = output / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(
                self.rewrite(body, url, pages, folder, here, output, tutorial), encoding="utf-8"
            )
        return len(pages)

    def rewrite(self, body, url, pages, folder, here, output, tutorial):
        def relative(path):
            return posixpath.relpath(path, here)

        def link(match):
            attribute, value = match.group(1), html.unescape(match.group(2))
            if not value.startswith(("/", "?")):
                return match.group(0)
            target, _, anchor = urljoin(url, value).partition("#")
            if urlsplit(target).path == "/demo/reset/":
                return f'{attribute}="{relative("index.html")}"'
            if target in pages:
                suffix = f"#{anchor}" if anchor else ""
                return f'{attribute}="{relative(posixpath.join(folder, file_for(target)))}{suffix}"'
            return f'{attribute}="#" data-preview'

        def asset(match):
            tag, code = match.group(1), match.group(2)
            extension = "css" if tag == "style" else "js"
            name = f"{hashlib.sha1(code.encode()).hexdigest()[:12]}.{extension}"
            (output / "assets" / name).write_text(code, encoding="utf-8")
            if tag == "style":
                return f'<link rel="stylesheet" href="{relative("assets/" + name)}">'
            return f'<script src="{relative("assets/" + name)}"></script>'

        body = re.sub(r'<input type="hidden" name="csrfmiddlewaretoken"[^>]*>', "", body)
        body = re.sub(r'\s(?:onsubmit)="[^"]*"', "", body)
        body = re.sub(r"<(style|script)>(.*?)</\1>", asset, body, flags=re.S)
        body = re.sub(r'\b(href|action)="([^"]*)"', link, body)

        config = json.dumps({
            "root": relative(".") + "/",
            "datasets": {key: name for key, name in DATASETS.items() if key},
            "tutorial": tutorial,
        }).replace("<", "\\u003c")
        head = (
            f"<head>\n    <script>window.STATIC_DEMO = {config};</script>\n"
            f'    <script src="{relative("assets/static-demo.js")}"></script>'
        )
        return body.replace("<head>", head, 1)
