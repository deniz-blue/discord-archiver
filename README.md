# discord-archiver

Saves Discord channels, threads and server settings through a bot, as the raw API data, and shows them on a local page. Never writes to Discord. Python standard library only.

## Setup

- Python 3.14
- `pipx install git+https://github.com/deniz-blue/discord-archiver`, or run `./discord-archiver` from a clone
- a bot in the server, its token in `DISCORD_TOKEN`, `DISCORD_BOT_TOKEN`, `BOT_TOKEN` or `TOKEN`, from the environment or a `.env` in the current folder
- `TOS_BREAKING_USER_TOKEN` takes a user token, used only when no bot token is set; this breaks Discord's terms and the account can be banned
- intents: Message Content (else message text comes back empty) and Server Members (thread members)
- permissions: View Channels and Read Message History; Manage Threads for private archived threads; Manage Server for the `automod` and `welcome-screen` parts

## Specs and parts

`SPEC`
- a path `server/channel/thread`, or `@me/channel` for a DM; it selects every node on the path, nothing under the last part
- `456` is the server, `456/123` the server and channel 123, `456/123/*` those and every thread of 123, `456/*` the server and every channel, `456/*/*` everything
- `*` matches any one level, threads active and archived
- a Discord link or a bare id works too; thread and message links become the full path
- `!SPEC` excludes what its last part matches and everything under it: `!456/999` drops channel 999 and its threads, not the server

`PARTS`, comma separated, none means every part that fits
- each selected server, channel and thread is saved itself whatever the parts
- server: `channels`, `roles`, `emoji`, `stickers`, `automod`, `onboarding`, `verification`, `welcome-screen`, `events`; `guild` is all of them
- channels and threads: `messages`, `members` (of a thread), and the media of new messages: `attachments`, `embeds`, `avatars`, `message-emoji`, `message-stickers`; `media` is those five
- a part that fits nothing the spec selects is an error, and media parts need `messages`

## Commands

`discord-archiver download SPEC [PARTS] [--recheck 3d] [--since DATE]`
- messages: what's new since the last run, plus the last `--recheck` again for edits and deletions
- `--since` sets where a channel's first download starts
- server parts get a new snapshot only when something differs from the last one

`discord-archiver auto add SPEC [PARTS] [--every 5m]`, `auto add '!SPEC'`, `auto remove SPEC`, `auto list`
- rules live in `auto-rules.txt` in the archive, one per line: `spec [parts] [every]`
- a `!` line takes its nodes out of the rules above it
- `add` checks the spec against Discord and stores the full path; adding a spec again replaces its line and moves it to the end
- `list` shows each rule with its last run

`discord-archiver auto update`
- runs the rules that are due and prints per channel what was new, edited and deleted

`discord-archiver auto install-systemd`
- writes a user service and a 1-minute timer running `auto update` to `~/.config/systemd/user`, and prints how to enable them
- the token comes from `~/.config/discord-archiver/env` (`DISCORD_TOKEN=…`), which you write

`discord-archiver serve [--port N] [--renderer DIST]`
- the archive at http://127.0.0.1:8000: every channel, thread and DM, 100 messages a page
- messages are drawn by [discord-message-renderer](https://github.com/deniz-blue/discord-message-renderer): `pnpm build` in its repo, then pass its `dist` folder or set `$DISCORD_MESSAGE_RENDERER`
- loads nothing from outside 127.0.0.1: attachments, avatars, emoji and stickers come from the archive; Unicode emoji don't show
- edited messages show "(edited)", deleted ones say when the deletion was noticed

## The archive

`$DISCORD_ARCHIVE`, else `$XDG_DATA_HOME/discord-archiver`. Files are only ever appended to or added, except the two `auto-` files.

```
guilds/<id>/
  channels/<id>/
    channel.jsonl       the channel, again when anything but its counters changes
    messages.jsonl      every message, again when it changes; the last line is current
    deleted.jsonl       {id, noticed} per message that disappeared
    members.json        a thread's members
    state.json          where the next download starts
  settings/<YYYY-MM-DD-HHMM>/
    <part>.json         or <part>.error where Discord refused; emoji and events are emojis.json and scheduled-events.json
dms/<user id>-<user id>/
                        a DM, laid out like a channel
media/<aa>/<sha256>.<ext>
                        one file per content
media.jsonl             {url, status, sha256, file} per URL, without its expiring query
auto-rules.txt          the auto rules
auto-last-runs.json     when each rule last ran
```

- a message gets a new line when its text, edit time, pin, flags, attachments or embed count change; reactions don't count

## Development

- tests: `python3 -m unittest discover -s tests`
- written with Claude

MIT
