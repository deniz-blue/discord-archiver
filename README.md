# discord-archiver

Keeps Discord channels, threads and server settings as raw API data. Read-only, Python's standard library only.

```
DISCORD_TOKEN=… discord-archiver sync [--no-media] [--recheck-days N] ID…
```
- IDs are channels, threads or guilds; a guild means every channel the bot can read
- media covers attachments, embed images, stickers, avatars of authors and replied-to authors, and custom emoji in text and reactions
- a channel brings its threads, active and archived
- fetches what's new since the last run, and the last 3 days again for edits and deletions

```
DISCORD_TOKEN=… discord-archiver snapshot-settings GUILD_ID…
```
- saves the guild, channels, roles, AutoMod, onboarding and the rest, one file each

```
discord-archiver serve [--port N] [--renderer DIST]
```
- shows the archive at http://127.0.0.1:8000: every channel, thread and DM, 100 messages a page, newest last
- messages are drawn by [discord-message-renderer](https://github.com/deniz-blue/discord-message-renderer) from a local build: run `pnpm build` in its repo, then pass its `dist` folder or set `$DISCORD_MESSAGE_RENDERER`
- the browser loads nothing from outside 127.0.0.1: attachments, embed images, avatars, custom emoji and stickers come from `media/`; Unicode emoji don't show
- edited messages show "(edited)", deleted ones get a line saying when the deletion was noticed

## The archive

`$DISCORD_ARCHIVE`, else `$XDG_DATA_HOME/discord-archiver`. Files are only appended to or added.

```
guilds/<id>/
  channels/<id>/
    channel.jsonl       the channel, again when anything but its counters changes
    messages.jsonl      every message, again when it changes; the last line is current
    deleted.jsonl       {id, noticed} per message that disappeared
    members.json        a thread's members
    state.json          where the next sync starts
  settings/<YYYY-MM-DD-HHMM>/
    <part>.json         or <part>.error where Discord refused
dms/<user id>-<user id>/
                        a DM, laid out like a channel
media/<aa>/<sha256>.<ext>
                        attachments, embed images, stickers, avatars and custom emoji, one file per content
media.jsonl             {url, status, sha256, file} per URL, without its expiring query
```

- a message gets a new line when its text, edit time, pin, flags, attachments or embed count change; reactions don't count

Tests: `python3 -m unittest tests/test_archiver.py`
