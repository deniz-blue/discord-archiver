import http.server
import shutil
from functools import partial
from pathlib import Path

CONTENT_SECURITY_POLICY = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                           "frame-ancestors 'self'")


class ArchiveRequestHandler(http.server.BaseHTTPRequestHandler):
    __slots__ = ('site',)

    def __init__(self, *arguments, site, **keywords):
        self.site = site
        super().__init__(*arguments, **keywords)

    def own_hosts(self):
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def do_GET(self):
        host = self.headers.get("Host", "")
        if host not in self.own_hosts():
            self.send_error(403, "only reachable as 127.0.0.1 or localhost")
            return
        response = self.site.respond(self.path, f"http://{host}")
        is_file = isinstance(response.body, Path)
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(response.body.stat().st_size if is_file else len(response.body)))
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if not is_file:
            self.wfile.write(response.body)
            return
        with open(response.body, "rb") as data:
            shutil.copyfileobj(data, self.wfile)


def local_server(site, port):
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), partial(ArchiveRequestHandler, site=site))
