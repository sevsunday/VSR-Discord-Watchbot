# WatchBot user guide

WatchBot posts [Battlezone II: Combat Commander](https://store.steampowered.com/app/624970/Battlezone_Combat_Commander/) strat games hosted by known VSR hosts, and keeps each game's card up to date while it runs.

## Game cards

When a watched host starts a game, WatchBot posts a **Game Up** message with a card:

| Part | What it shows |
| --- | --- |
| Title | The game name. 🔵 means it's in the lobby, 🟢 means it's being played. |
| View in Browser | A link to the live game list on [vsr.bz](https://vsr.bz/gw/), like the original GameWatch. |
| Host, Players, Status | Who's hosting, how full it is, and how long it's been in the lobby or in game. |
| Mode, NAT Type, Version | Game mode (STRAT, MPI and so on), the host's network type, and the game version. |
| Team 1 / Team 2 | Each player with kills/deaths/score. `C:` marks the commander. Names link to Steam or GOG profiles. |
| Map | Map name and file, with size and pool count for VSR maps. The picture is the map preview. |
| Game Mod, Locked | The mod the game runs, and whether the game is locked. |
| Footer | When the card was last updated, shown by Discord in your own time zone. |

The card refreshes about every 30 seconds.

### Buttons

- **Join Game** opens the game's join page on vsr.bz. Your browser asks to open Steam, then Steam asks to launch Battlezone II with the game's join code. Click **Continue** and it starts and connects you. If nothing happens, click **Open in Steam** on that page, or copy the Steam command it shows and paste it into your browser's address bar. Discord buttons can't open `steam://` links directly, which is why the page sits in between.
- On a game with a very long name and many mods, the link is too long for a Discord button. Join Game then sends you a private reply with the Steam command to paste into **Win+R** instead.
- **View in Browser** opens the live game list on [vsr.bz](https://vsr.bz/gw/).
- **Map details** opens the map's page on vsr.bz.

Having trouble joining? The card links to [How to switch game versions](https://vsr.bz/beta).

### Rounds and endings

- When a round finishes and the players go back to the lobby, that round's card turns red (**❌ Game Ended**) and a fresh card is posted for the next round. New rounds don't ping anyone.
- When the host closes the game, the last card turns red (**❌ Session Ended**). Ended cards keep the mode, NAT type and version, and their Status shows how long the round ran.
- A red card keeps the game as it was played. **Players** shows the most players who were in the game at once, and the teams list everyone who played, with their last kills/deaths/score. Anyone who left before the end is marked **· left**.

### Join/leave threads

Each card has a thread under it, named after the game and round. Every time someone joins or leaves, a line like this is posted there:

> **6/8** · Ion left, Raptor joined

Threads keep the channel tidy: the channel shows only game cards. A thread is archived when its card ends. Some servers turn threads off, and then these lines go in the channel itself.

## Commands

Replies to these commands are only visible to you.

| Command | What it does |
| --- | --- |
| `/games` | Lists every BZ2 game running right now, not just watched ones. ⭐ marks games WatchBot posted. |
| `/game name` | Shows the full card for one game. Start typing and pick from the list. |
| `/map name` | Shows a VSR map's size, pools, scrap and author. Start typing and pick from the list. |
| `/notify` | Turns new-game pings on or off for you. |
| `/help` | A short summary with links to these guides. |

## Pings

If your server has a game ping role, WatchBot mentions it once when a new game goes up. Run `/notify` to get the role, and run it again to drop it.

## Why isn't my game posted?

WatchBot only posts a game when all of these are true:

1. It's a **STRAT** game.
2. The **host** is on WatchBot's host list. Ask the bot owner to add you.
3. The game isn't named `test`. Hosts can use that name to keep a game off the feed.
