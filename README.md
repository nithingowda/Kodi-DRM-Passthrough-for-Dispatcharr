<p align="center">
  <img src="https://github.com/nithingowda/Kodi-DRM-Passthrough-for-Dispatcharr/blob/main/logo.png" alt="Kodi DRM Passthrough logo" width="128">
</p>

# Kodi DRM Passthrough for Dispatcharr

A [Dispatcharr](https://github.com/Dispatcharr/Dispatcharr) plugin that keeps your provider's `#KODIPROP` lines in Dispatcharr's own M3U links, so players that support them can play DRM channels.

Dispatcharr drops `#KODIPROP` lines when it imports a playlist. Without them, a player doesn't know which licence server to use. This plugin puts them back.

```m3u
#EXTINF:-1 tvg-id="101" tvg-name="Example Channel" group-title="News",Example Channel
#KODIPROP:inputstream=inputstream.adaptive
#KODIPROP:inputstream.adaptive.manifest_type=mpd
#KODIPROP:inputstream.adaptive.license_type=com.widevine.alpha
#KODIPROP:inputstream.adaptive.license_key=https://provider.example/key/101
http://192.168.1.10:9191/proxy/ts/stream/<channel-uuid>
```

> This plugin does not decrypt anything or provide keys. It only passes on the lines that are already in your provider's playlist. Use it with streams you are allowed to watch.

![Plugin page](images/plugin-page.png)

## Features

- Works with your existing `/output/m3u` and `get.php` links. No extra link, port or service.
- Tags update by themselves after every M3U refresh.
- One button to run or stop it, without disabling the plugin.
- Names the DRM channels that were skipped and tells you how to fix them.
- Makes no changes to Dispatcharr's files or database.
- If anything goes wrong, players get Dispatcharr's normal playlist.

## Requirements

- Dispatcharr with plugin support. Tested with v0.35.0.
- A standard M3U account whose playlist contains `#KODIPROP` lines.
- A player that supports `#KODIPROP` lines and your stream's DRM type.
- The player must be able to reach the provider's stream and licence addresses.

## Install

1. Download the plugin zip.
2. In Dispatcharr, open **Plugins** and import the zip.
3. Enable **Kodi DRM Passthrough for Dispatcharr**.
4. Refresh the M3U account that has your DRM channels.

To update, import the new zip and confirm the overwrite. Your saved tags and the running or stopped state are kept.

## Set up your DRM channels

For each DRM channel:

1. Put the DRM stream **first** in the channel.
2. Set the channel's **Stream Profile** to **Redirect**.
3. Reload the playlist in your player.

It's best to keep only the DRM stream on these channels. If Dispatcharr switches to a normal backup stream, the DRM lines no longer match it and playback can fail.

### Why Redirect?

With Redirect, Dispatcharr sends the player to the provider's DRM stream, and the player requests the licence itself. With any other profile, Dispatcharr doesn't pass the DRM stream through, so the lines can't work. The plugin leaves those channels unchanged.

## Buttons

| Button | What it does |
|---|---|
| **Run** / **Stop** | Starts or stops adding DRM tags. It stays stopped until you press Run, even after a restart. |
| **Update DRM tags (optional)** | Reads the tags from your downloaded playlists again. You rarely need it. |

## Check that it works

```bash
curl -s 'http://<dispatcharr-address>:9191/output/m3u' | grep -B1 -A4 'KODIPROP:inputstream='
```

You should see the `#KODIPROP` lines above the URL of each DRM channel.

## Troubleshooting

| Problem | What to do |
|---|---|
| **Channels with DRM tags: 0** | Refresh the M3U account, then check that the DRM stream is first in the channel. |
| **DRM channels skipped** | Set the Stream Profile of the named channels to **Redirect**. |
| No KODIPROP lines were found | Check that your provider's playlist contains `#KODIPROP` lines, then refresh the account. |
| Tags are there, but the channel doesn't play | Check that the player can reach the stream and licence addresses, and that it supports the DRM type. |
| It works by M3U link but not by Xtream login | Use the M3U link. The Xtream API has no field for DRM tags. |

## Limitations

- **M3U links only.** Xtream Codes logins can't carry DRM tags.
- **No Dispatcharr proxying for DRM channels.** The player connects to the provider directly.
- **Zipped playlists aren't read.** The source must be a normal M3U link or file.
- **Unofficial hook.** Dispatcharr has no plugin hook for playlist output, so the plugin wraps its `generate_m3u` function while it runs. A future Dispatcharr update could stop the tags from appearing.

## Security

Dispatcharr's `/output/m3u` link has no password. With this plugin, it also contains the licence addresses from your provider's playlist. Limit access to it in Dispatcharr's Network Access settings, and don't share your playlist files.

## Uninstall

Press **Uninstall Plugin** on the plugin's page. Dispatcharr goes back to its normal playlist.

## Author

Made by [Nithin Gowda](https://github.com/nithingowda).

This is a community plugin. It is not affiliated with or endorsed by Dispatcharr or Kodi.
