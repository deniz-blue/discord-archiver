from datetime import datetime


def deleted_note(noticed):
    return f"-# deleted, noticed <t:{int(datetime.fromisoformat(noticed).timestamp())}:f>"


def marked_deleted(message, noticed):
    content = message.get("content") or ""
    note = deleted_note(noticed)
    return {**message, "content": f"{content}\n{note}" if content else note}


def current_messages(rows, deleted_rows):
    latest = {row["id"]: row for row in rows}
    noticed = {row["id"]: row["noticed"] for row in deleted_rows}
    ordered = sorted(latest.values(), key=lambda message: int(message["id"]))
    return [marked_deleted(message, noticed[message["id"]]) if message["id"] in noticed else message
            for message in ordered]


def page_count(total, size):
    return max(1, -(-total // size))


def requested_page(value, count):
    return min(max(int(value), 1), count) if value and value.isdigit() else count


def page_of(items, number, size):
    return items[(number - 1) * size:number * size]


def embed_with_local_media(embed, local_url_of):
    def localized(media):
        return {**media, "url": local_url_of(media.get("proxy_url") or media.get("url", "")) or media.get("url")}
    return {**embed, **{kind: localized(embed[kind]) for kind in ("image", "thumbnail") if embed.get(kind)}}


def with_local_media(message, local_url_of):
    return {**message,
            "attachments": [{**attachment, "url": local_url_of(attachment["url"]) or attachment["url"]}
                            for attachment in message.get("attachments", ())],
            "embeds": [embed_with_local_media(embed, local_url_of) for embed in message.get("embeds", ())]}


def renderer_input(messages, channels, roles, now):
    return {"context": {"channels": {channel["id"]: {"id": channel["id"], "name": channel["name"]}
                                     for channel in channels if channel.get("name")},
                        "roles": {role["id"]: role for role in roles},
                        "now": now.isoformat()},
            "messages": messages}
