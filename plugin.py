"""Add the provider's #KODIPROP lines to Dispatcharr's own M3U links.

Dispatcharr drops #KODIPROP lines when it imports a playlist, but it keeps the
downloaded file. After each M3U refresh this plugin saves the lines from that
file in its data folder.

Dispatcharr has no official hook for its playlist output, so the plugin replaces
generate_m3u() in apps.output.views with a wrapper. Both /output/m3u and get.php
use that function. The wrapper calls the original function, then adds the saved
lines. If anything goes wrong, or the plugin is stopped or disabled, it returns
the original playlist unchanged.

The Stop button creates a file in the data folder, and the Run button removes it.
All web workers check that file on every playlist request, so both buttons work
everywhere at once and the choice survives restarts. Only the button that applies
is shown. That needs manifest_version 1, because Dispatcharr takes the buttons of
newer manifests from plugin.json, where they cannot change.

The lines are only added where the player really opens the provider's DRM stream:
channels that use the Redirect stream profile, and provider URLs (direct=true).
With any other profile the player receives video from Dispatcharr, and the lines
would break playback.
"""
import json
import logging
import os
import re
from functools import wraps

logger = logging.getLogger(__name__)

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_KEY = os.path.basename(PLUGIN_DIR).replace(" ", "_").lower()
SAVED_LINES_FILE = "kodi_props.json"
STOPPED_FILE = "stopped"
TASK_HISTORY_LIMIT = 3
KODIPROP = "#KODIPROP:"
MAX_CHANNEL_NAMES = 5  # skipped channels to name in the warning
HOW_TO_FIX = (
    "To fix this, edit each skipped channel on the Channels page and change its "
    "Stream Profile to Redirect."
)

# Dispatcharr's own channel URLs, without the scheme and host:
#   /proxy/ts/stream/<channel uuid>             from /output/m3u
#   /live/<username>/<password>/<channel id>    from get.php
CHANNEL_PATH_RE = re.compile(
    r"^/(?:proxy/ts/stream/(?P<uuid>[0-9a-f-]{36})|live/[^/]+/[^/]+/(?P<id>\d+))(?:\?|$)"
)


class Plugin:
    def __init__(self):
        with open(os.path.join(PLUGIN_DIR, "plugin.json"), encoding="utf-8") as file:
            manifest = json.load(file)
        self.name = manifest["name"]
        self.version = manifest["version"]
        self.description = manifest["description"]
        self.author = manifest["author"]
        self.fields = manifest["fields"]
        self.all_actions = manifest["actions"]
        self.actions = self.all_actions

        # Dispatcharr creates this object in every web and Celery worker, at
        # startup and after the plugin is enabled or updated.
        install_hook()
        self.trim_task_history()

    def get_fields(self, context):
        """Show the current state on the Plugins page, and only the button that applies.

        Dispatcharr calls this just before it reads self.actions.
        """
        fields = list(self.fields)
        if is_stopped(context["data_dir"]):
            status = "Stopped. Players get Dispatcharr's normal playlist. Press Run to start."
            hidden_button = "stop_hook"
        else:
            status, warning = running_status(context["data_dir"])
            if warning:
                fields.insert(0, warning)
            hidden_button = "run_hook"
        self.actions = [a for a in self.all_actions if a["id"] != hidden_button]
        field = {"id": "status", "label": "Status", "type": "info", "description": status}
        return [field, *fields]

    def trim_task_history(self):
        trim_task_history([a["id"] for a in self.all_actions])

    def run(self, action, params, context):
        self.trim_task_history()
        if action == "run_hook":
            return run_hook(context)
        if action == "stop_hook":
            return stop_hook(context)
        if action == "update_tags":
            result = update_tags(context)
            # After an M3U refresh there is no need to reload the Plugins page.
            return result if params.get("event") else refresh_status(result)
        return {"status": "error", "message": f"Unknown action: {action}"}

    def stop(self, context):
        # Dispatcharr calls this when the plugin is disabled, deleted or reloaded.
        # It is not the Stop button. Other workers stop adding lines at once too,
        # because the wrapper checks on every request whether the plugin is enabled.
        remove_hook()


# --- Run and Stop buttons ----------------------------------------------------


def run_hook(context):
    path = os.path.join(context["data_dir"], STOPPED_FILE)
    if os.path.exists(path):
        os.remove(path)
    result = update_tags(context)
    result["message"] = f"Running. {result['message']}"
    return refresh_status(result)


def stop_hook(context):
    with open(os.path.join(context["data_dir"], STOPPED_FILE), "w", encoding="utf-8"):
        pass  # the file only needs to exist
    return refresh_status(
        {
            "status": "ok",
            "message": "Stopped. Players get the normal playlist until you press Run.",
        }
    )


def is_stopped(data_dir):
    return os.path.exists(os.path.join(data_dir, STOPPED_FILE))


def running_status(data_dir):
    """Return the Status text and, if DRM channels are skipped, a warning field.

    This is checked each time the plugin is loaded. Dispatcharr shows field text
    in its own colors, so the warning sign is what makes the warning stand out.
    """
    try:
        kodi_props = load_saved_lines(data_dir)
        channel_props, skipped_channels = find_drm_channels(kodi_props)
    except Exception:
        logger.exception("Kodi DRM Passthrough for Dispatcharr: could not check the channels")
        return "Running.", None

    status = f"Running. {describe_tags(kodi_props, channel_props, skipped_channels)}"
    if not skipped_channels:
        return status, None
    return status, {
        "id": "skipped",
        "label": f"\u26a0\ufe0f {describe_skipped(skipped_channels)}",
        "type": "info",
        "description": (
            f"{HOW_TO_FIX} Players get the change the next time they load the "
            "playlist. To update this message, press Update DRM tags."
        ),
    }


def describe_tags(kodi_props, channel_props, skipped_channels):
    tagged = len(channel_props) // 2  # each channel is listed by uuid and by id
    message = f"Channels with DRM tags: {tagged}."
    if not kodi_props:
        message += (
            " No KODIPROP lines were found in your downloaded playlists. "
            "Refresh the M3U account that has DRM channels."
        )
    elif not tagged and not skipped_channels:
        message += (
            " Put the DRM stream first in a channel and change the channel's "
            "Stream Profile to Redirect."
        )
    return message


def describe_skipped(skipped_channels):
    names = ", ".join(c.get_effective_name() for c in skipped_channels[:MAX_CHANNEL_NAMES])
    more = len(skipped_channels) - MAX_CHANNEL_NAMES
    if more > 0:
        names += f" and {more} more"
    return f"DRM channels skipped: {len(skipped_channels)} ({names})"


def refresh_status(result):
    """Ask Dispatcharr to rebuild the status and button on the Plugins page."""
    return {**result, "_dispatcharr": {"refresh": "plugin"}}


def trim_task_history(current_actions):
    """Keep this plugin's newest runs, and drop runs of buttons from old versions."""
    try:
        from apps.plugins.task_history import _history_keys, get_task_history
        from core.utils import RedisClient

        kept = 0
        expired = []
        for task in get_task_history(PLUGIN_KEY):  # newest first
            if task.get("action_id") in current_actions and kept < TASK_HISTORY_LIMIT:
                kept += 1
            else:
                expired.append(task["task_id"])
        if expired:
            order_key, data_key = _history_keys(PLUGIN_KEY)
            client = RedisClient.get_client()
            client.zrem(order_key, *expired)
            client.hdel(data_key, *expired)
    except Exception:
        logger.warning("Kodi DRM Passthrough for Dispatcharr: could not trim the task history", exc_info=True)


# --- Hook into Dispatcharr's playlist output ---------------------------------


def install_hook():
    from apps.output import views

    remove_hook()  # an older version of this plugin may still be installed
    original = views.generate_m3u

    @wraps(original)
    def generate_m3u_with_kodi_props(request, profile_name=None, user=None):
        response = original(request, profile_name, user)
        try:
            add_lines_to_response(response, request, user)
        except Exception:
            logger.exception("Kodi DRM Passthrough for Dispatcharr: returning the playlist unchanged")
        return response

    generate_m3u_with_kodi_props.kodi_drm_original = original
    views.generate_m3u = generate_m3u_with_kodi_props


def remove_hook():
    from apps.output import views

    original = getattr(views.generate_m3u, "kodi_drm_original", None)
    if original is not None:
        views.generate_m3u = original


def add_lines_to_response(response, request, user):
    from apps.plugins.loader import PluginManager
    from apps.plugins.models import PluginConfig
    from core.utils import build_absolute_uri_with_port

    if response.status_code != 200:
        return
    if not PluginConfig.objects.filter(key=PLUGIN_KEY, enabled=True).exists():
        return
    plugin = PluginManager.get().get_plugin(PLUGIN_KEY)
    if plugin is None or is_stopped(plugin.data_dir):
        return
    kodi_props = load_saved_lines(plugin.data_dir)
    if not kodi_props:
        return

    channel_props, _ = find_drm_channels(kodi_props, user)
    server_url = build_absolute_uri_with_port(request, "")
    playlist = response.content.decode("utf-8")
    response.content = add_lines(playlist, server_url, channel_props, kodi_props)


def add_lines(playlist, server_url, channel_props, kodi_props):
    """Return the playlist with #KODIPROP lines above the URLs that need them."""
    output = []
    for line in playlist.split("\n"):
        if line and not line.startswith("#"):
            if line.startswith(f"{server_url}/"):
                match = CHANNEL_PATH_RE.match(line[len(server_url):])
                lines = channel_props.get(match["uuid"] or match["id"]) if match else None
            else:
                lines = kodi_props.get(line)  # a provider URL from direct=true
            already_added = output and output[-1].startswith(KODIPROP)
            if lines and not already_added:
                output.extend(lines)
        output.append(line)
    return "\n".join(output)


def find_drm_channels(kodi_props, user=None):
    """Match channels to #KODIPROP lines through the stream they play first.

    Returns ({channel uuid and channel id: lines} for channels that use the
    Redirect profile, DRM channels skipped because they use another profile).
    """
    from django.db.models import Prefetch

    from apps.channels.models import Channel, Stream
    from apps.m3u.models import M3UAccountProfile
    from apps.m3u.utils import get_allowed_m3u_profiles

    # Dispatcharr skips streams from accounts that this user cannot play.
    allowed_profiles = get_allowed_m3u_profiles(user) if user else None
    if allowed_profiles is not None:
        usable_accounts = {account for account, found in allowed_profiles.items() if found}
    else:
        usable_accounts = set(
            M3UAccountProfile.objects.filter(
                is_active=True, is_default=True, m3u_account__is_active=True
            ).values_list("m3u_account_id", flat=True)
        )

    ordered_streams = Stream.objects.only("id", "url", "m3u_account_id").order_by(
        "channelstream__order"
    )
    channels = (
        Channel.objects.filter(streams__url__in=list(kodi_props))
        .distinct()
        .select_related("stream_profile", "override__stream_profile")
        .prefetch_related(Prefetch("streams", queryset=ordered_streams))
        .order_by("channel_number", "id")
    )

    channel_props = {}
    skipped_channels = []
    for channel in channels:
        first_stream = next(
            (s for s in channel.streams.all() if s.m3u_account_id in usable_accounts),
            None,
        )
        if first_stream is None or first_stream.url not in kodi_props:
            continue
        if channel.get_stream_profile().is_redirect():
            lines = kodi_props[first_stream.url]
            channel_props[str(channel.uuid)] = lines
            channel_props[str(channel.id)] = lines
        else:
            skipped_channels.append(channel)
    return channel_props, skipped_channels


# --- Save the lines after an M3U refresh -------------------------------------


def update_tags(context):
    from apps.output import views

    delete_old_playlist_file(context)
    kodi_props = save_lines(context["data_dir"])
    channel_props, skipped_channels = find_drm_channels(kodi_props)
    if not hasattr(views.generate_m3u, "kodi_drm_original"):
        return {"status": "error", "message": "The playlist hook is not installed."}
    message = describe_tags(kodi_props, channel_props, skipped_channels)
    if skipped_channels:
        message += f" {describe_skipped(skipped_channels)}. {HOW_TO_FIX}"
    if is_stopped(context["data_dir"]):
        message += " The plugin is stopped, so press Run to use the tags."
    return {
        "status": "ok" if channel_props and not skipped_channels else "partial",
        "message": message,
    }


def save_lines(data_dir):
    """Save {account id: {stream URL: lines}} and return the lines by stream URL."""
    from apps.m3u.models import M3UAccount
    from apps.m3u.tasks import _open_m3u_text_source, m3u_dir

    path = os.path.join(data_dir, SAVED_LINES_FILE)
    previous = read_json(path)
    accounts = {}
    for account in M3UAccount.objects.filter(
        is_active=True, account_type=M3UAccount.Types.STADNARD
    ):
        account_id = str(account.id)
        if account.server_url:
            source = os.path.join(m3u_dir, f"{account.id}.m3u")
        else:
            source = account.file_path
        if source and os.path.exists(source) and not source.endswith(".zip"):
            with _open_m3u_text_source(source) as lines:
                accounts[account_id] = parse_kodi_props(lines)
        elif account_id in previous:
            # The download is gone after the container is recreated. Keep the
            # saved lines until the next refresh.
            accounts[account_id] = previous[account_id]

    if accounts != previous:
        temporary_path = f"{path}.tmp"
        with open(temporary_path, "w", encoding="utf-8") as file:
            json.dump(accounts, file)
        os.replace(temporary_path, path)
    return merge_accounts(accounts)


def parse_kodi_props(lines):
    kodi_props = {}
    pending = []
    for line in lines:
        line = line.strip()
        if line.startswith(KODIPROP):
            pending.append(line)
        elif line and not line.startswith("#"):
            if pending:
                kodi_props[line] = pending
                pending = []
    return kodi_props


def load_saved_lines(data_dir):
    return merge_accounts(read_json(os.path.join(data_dir, SAVED_LINES_FILE)))


def merge_accounts(accounts):
    return {url: lines for props in accounts.values() for url, lines in props.items()}


def read_json(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def delete_old_playlist_file(context):
    """Remove the separate /logos/kodi-*.m3u playlist that versions 1.0 and 1.1 made."""
    token_path = os.path.join(context["data_dir"], "token.txt")
    if not os.path.exists(token_path):
        return
    with open(token_path, encoding="utf-8") as file:
        token = file.read().strip()
    logos_dir = context["dispatcharr"]["directories"]["logos"]
    playlist_path = os.path.join(logos_dir, f"kodi-{token}.m3u")
    if token and os.path.exists(playlist_path):
        os.remove(playlist_path)
    os.remove(token_path)
