# discord-archiver

Back up Discord servers, channels, threads and DMs as the raw API data, keep them up to date on a timer, and read them in a browser. Read-only: it never writes to Discord.

```sh
discord-archiver download 'https://discord.com/channels/456/123'   # a channel
discord-archiver download '456/123/*'                               # a channel and its threads
discord-archiver auto add '456/*' messages,media --every 10m        # every channel, every 10 minutes
discord-archiver auto install-systemd
discord-archiver serve                                              # http://127.0.0.1:8000
```

## Install

Python 3.14, standard library only.

```sh
pipx install git+https://github.com/deniz-blue/discord-archiver
```

Or run `./discord-archiver` from a clone.

## Token

A bot token in `DISCORD_TOKEN`, `DISCORD_BOT_TOKEN`, `BOT_TOKEN` or `TOKEN`, from the environment or a `.env` in the current folder.

The bot needs:
- intents: Message Content (else message text comes back empty), Server Members (for thread members)
- permissions: View Channels, Read Message History; Manage Threads for private archived threads; Manage Server for `automod` and `welcome-screen`

`TOS_BREAKING_USER_TOKEN` takes a user token instead, used only when no bot token is set. This breaks Discord's terms and the account can be banned.

## What to save

A spec is a path `server/channel/thread`. It saves everything on the path and nothing below its last part.

| Spec | Saves |
|---|---|
| `456` | the server |
| `456/123` | the server and channel 123, no threads |
| `456/123/*` | the server, channel 123 and all its threads |
| `456/*` | the server and every channel |
| `456/*/*` | everything |
| `@me/789` | a DM |
| `!456/999` | in auto rules: drop channel 999 and its threads |

`*` covers active and archived threads. A Discord link or a bare id works as a spec too.

Parts pick what to fetch, comma separated after the spec. None means every part that fits.

| On | Parts | Group |
|---|---|---|
| servers | `channels` `roles` `emoji` `stickers` `automod` `onboarding` `verification` `welcome-screen` `events` | `guild` |
| channels, threads | `messages` `members` | |
| channels, threads | `attachments` `embeds` `avatars` `message-emoji` `message-stickers` | `media` |

Media parts need `messages`. A part that fits nothing in the spec is an error.

## Commands

`--root DIR` before any command picks the archive folder.

### download

```sh
discord-archiver download SPEC [PARTS] [--recheck 3d] [--since 2026-11-01]
```

- fetches what's new since the last run, and the last `--recheck` again for edits and deletions
- `--since` is where a channel's first download starts
- server parts save a new snapshot only when something changed

### auto

```sh
discord-archiver auto add SPEC [PARTS] [--every 5m]
discord-archiver auto add '!SPEC'
discord-archiver auto remove SPEC
discord-archiver auto list
discord-archiver auto update
discord-archiver auto install-systemd
```

- rules live in `auto-rules.txt` in the archive, one per line, `spec [parts] [every]`; a `!` line drops its nodes from the rules above it
- `add` checks the spec against Discord first; adding a spec again replaces its line and moves it to the end
- `update` runs the rules that are due and prints what was new, edited and deleted
- `install-systemd` writes a user service and a one-minute timer that run `auto update`; put the token in `~/.config/discord-archiver/env`, then `systemctl --user enable --now discord-archiver.timer`
- durations: `s` `m` `h` `d` `w`

### serve

```sh
discord-archiver serve [--port 8000] [--renderer DIST]
```

- every channel, thread and DM, 100 messages a page
- messages are drawn by [discord-message-renderer](https://discord-message-renderer.tsx.lt): serve fetches its files from the live site once and serves them itself, so messages never leave this machine
- avatars, emoji, stickers and attachments come from the archive; Unicode emoji don't show
- `--renderer` or `$DISCORD_MESSAGE_RENDERER`: a local build (`pnpm build`, its `dist` folder) instead of the live site, for using it offline
- edited messages say "(edited)", deleted ones say when the deletion was noticed

## The archive

`$DISCORD_ARCHIVE`, else `$XDG_DATA_HOME/discord-archiver`. Files are only appended to, except the two `auto-` files.

```
guilds/<id>/
  channels/<id>/
    channel.jsonl         the channel, again when anything but its counters changes
    messages.jsonl        every message, again when it changes; the last line is current
    deleted.jsonl         {id, noticed} per deleted message
    members.json          a thread's members
    state.json            where the next download starts
  settings/<YYYY-MM-DD-HHMM>/
    <part>.json           or <part>.error where Discord refused; emoji and events are emojis.json and scheduled-events.json
dms/<user id>-<user id>/  laid out like a channel
media/<aa>/<sha256>.<ext> each file once
media.jsonl               {url, status, sha256, file} per URL, without its expiring query
auto-rules.txt
auto-last-runs.json
```

A message gets a new line when its text, edit time, pin, flags, attachments or embed count change. Reactions don't count.

## Development

```sh
python3 -m unittest discover -s tests
```

Written with Claude. MIT.
