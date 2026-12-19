# Nymph Nerds plugin for Mod Organizer 2

Adds Nexus-style **"Mod Manager Download"** buttons for [nymphnerds.com](https://nymphnerds.com) to Mod Organizer 2.
Click **Mod Manager** on a mod on nymphnerds.com and it downloads straight into MO2, with its name, version and page
filled in, and MO2 shows the usual update arrow when a newer version is posted.

Requires **Mod Organizer 2.5 or newer** on Windows, and a free nymphnerds.com account.

## Install

1. Download `NymphNerds-MO2-<version>.zip` from [Releases](../../releases).
2. Close MO2.
3. Extract the zip **into your MO2 folder** (the folder that has `ModOrganizer.exe` in it).
   The zip contains a `plugins\nymphnerds\` folder, so it merges into MO2's existing `plugins` folder.
   You should end up with `<MO2 folder>\plugins\nymphnerds\NymphHandler.exe`.
4. Start MO2. When it asks whether to handle "Mod Manager Download" links from nymphnerds.com, click **Yes**.
5. Click the **Tools** (puzzle piece) icon, then **Nymph Nerds**, then **Sign in to Nymph Nerds**.
   Use your nymphnerds.com username or email and password. Accounts made with Sign in with Nexus use **Sign in with browser**.

The first time you click **Mod Manager** on the site, your browser asks whether to open NymphHandler.
Tick "Always allow" and click Open.

## What it does

- Handles `nymphnerds://` links from the site's **Mod Manager** buttons
- Signs in to your nymphnerds.com account. Only a per-PC key is kept, in Windows Credential Manager (the same place MO2 keeps
  your Nexus key). Your password is never saved. You can remove the key any time from your profile on the site.
- Downloads through MO2's normal download manager, with resume
- Fills in the mod name, version, page and description, like a Nexus download
- Optionally installs the mod as soon as the download finishes
- Checks your installed Nymph Nerds mods for new versions when MO2 starts

## Settings

**Tools > Nymph Nerds** has the account, the link association, auto-install and the update check.
**Settings > Plugins > Nymph Nerds** has the same options plus the API address (only change that for testing).

## Uninstall

Delete `<MO2 folder>\plugins\nymphnerds`. To remove the link association too, delete the registry key
`HKEY_CURRENT_USER\Software\Classes\nymphnerds`.

## Layout

| Path | What |
|---|---|
| `plugins/nymphnerds/` | The MO2 plugin (Python / PyQt6) and `NymphHandler.exe` |
| `handler/NymphHandler/` | Source of `NymphHandler.exe`: forwards clicked links to MO2 over a named pipe, starting MO2 if needed (C#, .NET Framework 4.8) |

Build the handler on Windows with `dotnet build -c Release handler\NymphHandler`, then copy `NymphHandler.exe` into `plugins\nymphnerds\`.

## Credits

By Julio005 (bfam_cage), Nymphs Nerds.
