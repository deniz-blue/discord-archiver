import json
from html import escape

from .channel_index import channel_label

STYLE = """
body { margin: 0 auto; max-width: 60rem; padding: 1rem; background: #323339; color: #dbdee1; font: 16px sans-serif; }
a { color: #00a8fc; }
ul { list-style: none; padding: 0; }
li { padding: 0.15rem 0; }
.depth-1 { padding-left: 1.5rem; }
.pages { display: flex; gap: 1rem; color: #949ba4; }
#messages { display: block; width: 100%; height: 0; border: 0; }
"""


def document(title, body):
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
            f'<link rel="icon" href="data:,"><style>{STYLE}</style></head><body>{body}</body></html>')


def channel_item(channel, depth):
    return (f'<li class="depth-{depth}"><a href="/channels/{escape(channel["id"])}">'
            f'{escape(channel_label(channel))}</a></li>')


def channel_list_page(sections):
    body = "".join(f"<h2>{escape(heading)}</h2><ul>{''.join(channel_item(*row) for row in rows)}</ul>"
                   for heading, rows in sections)
    return document("Discord archive", f"<h1>Discord archive</h1>{body or '<p>The archive is empty.</p>'}")


def page_links(page, pages):
    older = f'<a href="?page={page - 1}">Older</a>' if page > 1 else "<span>Older</span>"
    newer = f'<a href="?page={page + 1}">Newer</a>' if page < pages else "<span>Newer</span>"
    return f'<p class="pages">{older}<span>Page {page} of {pages}</span>{newer}</p>'


def json_in_script(value):
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def channel_page(title, renderer_input, page, pages):
    links = page_links(page, pages)
    return document(title, f'<p><a href="/">All channels</a></p><h1>{escape(title)}</h1>{links}'
                           f'<iframe id="messages" title="Messages"></iframe>{links}'
                           f'<script type="application/json" id="renderer-input">{json_in_script(renderer_input)}'
                           f'</script><script src="/channel.js"></script>')
