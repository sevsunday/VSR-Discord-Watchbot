# WatchBot admin guide

For server admins who add WatchBot to a Discord server and set it up.

## What WatchBot is

WatchBot posts Battlezone II strat games hosted by known VSR hosts. It updates each game's card live and puts join/leave updates in a thread under each game. It replaces the older WatchBot webhook posts.

## 1. Invite the bot

Open the invite link from the bot owner. It looks like this:

```
https://discord.com/oauth2/authorize?client_id=<APP_ID>&scope=bot+applications.commands&permissions=309506165760
```

Pick your server and approve. You need the **Manage Server** permission to do this.

### What it asks for and why

| Permission | Why |
| --- | --- |
| View Channel | See the feed channel. |
| Read Message History | Find its own posts again after a restart. |
| Send Messages | Post game cards. |
| Embed Links | Show the cards. |
| Create Public Threads | Start a join/leave thread under each card. |
| Send Messages in Threads | Post join/leave updates in those threads. |
| Manage Roles | Let people opt in to game pings with `/notify`. It only ever changes the ping role you choose. |

WatchBot gets no admin rights and doesn't use the message content intent, so it can't read what people write.

## 2. Keep it in one channel (optional)

After inviting it:

1. In **Server Settings > Roles**, open the **WatchBot** role and turn off **View Channels**.
2. In your feed channel's **Edit Channel > Permissions**, add the **WatchBot** role and allow **View Channel**.

The bot will then only see and post in that channel.

## 3. Run `/watch setup`

```
/watch setup channel:#game-watch ping_role:@BZ2 Games
```

- **channel** is where game cards go.
- **ping_role** is optional. Leave it out for no pings.

WatchBot checks its permissions in that channel and tells you if anything is missing. Games that are already running show up within a minute. Setup never pings anyone. Only brand-new games do.

### Ping role checklist

For pings and `/notify` to work:

1. In **Server Settings > Roles**, open the ping role and turn on **Allow anyone to @mention this role**.
2. Drag the **WatchBot** role **above** the ping role in the role list. Discord only lets a bot hand out roles below its own.

## 4. Options

```
/watch options threads:False restart_notice:True
```

| Option | Default | What it does |
| --- | --- | --- |
| `threads` | on | Join/leave lines go in a thread under each card. Off puts them in the channel. |
| `restart_notice` | off | Posts a short notice in the feed channel whenever the bot restarts. |

Run `/watch options` with no choices to see the current settings.

The `/watch` commands only appear for people with **Manage Server**. You can change who sees them in **Server Settings > Integrations > WatchBot**.

## 5. After the switch

Once WatchBot is posting correctly, delete the old WatchBot webhook under **Server Settings > Integrations > Webhooks**.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Slash commands don't show up | New commands can take up to an hour to appear. Try restarting Discord. |
| No cards are posted | Run `/watch setup` again. It reports missing permissions. Check that a watched host is actually running a STRAT game with `/games`. |
| Cards post but there are no threads | WatchBot needs **Create Public Threads** and **Send Messages in Threads** in that channel. |
| The ping doesn't notify anyone | Turn on **Allow anyone to @mention this role** for the ping role. |
| `/notify` says it can't hand out the role | Give WatchBot **Manage Roles** and drag its role above the ping role. |
| A game isn't posted | Only STRAT games from hosts on the host list are posted, and games named `test` are skipped. Ask the bot owner to add a host. |

## Removing WatchBot

Kick it from the server. It forgets that server's settings right away.
