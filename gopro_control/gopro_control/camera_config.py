"""Parse and validate the camera configuration (no ROS dependency).

The same function is used by the ROS node (from its parameters) and by the
`gopro_check` tool (straight from the YAML files), so both agree on what a
valid configuration is.

Input is the contents of `ros__parameters` as a nested dict:

    camera_names: [GoPro1XAL, GoPro2XAL]
    http_timeout: 5.0
    cameras:
      GoPro1XAL: {connection: usb, serial: C3521324610794}
      GoPro2XAL: {connection: cohn, host: 192.168.50.12, username: gopro,
                  password: ..., cert_path: /path/GoPro2XAL_cohn.crt}
"""

import os
import re
from dataclasses import dataclass

from gopro_control.camera_class import CONNECTIONS, COHN, COHN_PORT, USB, \
    USB_PORT, GoPro, url_from_serial

NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')


class ConfigError(Exception):
    """Raised with every problem found, one per line."""


@dataclass
class CameraConfig:
    name: str
    connection: str
    url: str
    username: str = ''
    password: str = ''
    cert_path: str = ''
    video_preset_group: int = -1

    def make_camera(self, timeout):
        return GoPro(self.url, name=self.name, connection=self.connection,
                     timeout=timeout, username=self.username or None,
                     password=self.password or None,
                     cert_path=self.cert_path or None)


@dataclass
class Settings:
    cameras: list
    http_timeout: float = 5.0
    keep_alive_period: float = 3.0
    sync_camera_clocks: bool = False
    publish_events: bool = True


def _empty(v):
    return v is None or (isinstance(v, str) and v.strip() == '')


def parse_settings(params):
    errors = []
    names = params.get('camera_names') or []
    cams = params.get('cameras') or {}

    if not isinstance(names, (list, tuple)) or not names:
        raise ConfigError(
            'camera_names is empty or missing: list the cameras to use, '
            'e.g. camera_names: ["GoPro1XAL", "GoPro2XAL"]')

    seen = set()
    configs = []
    for name in names:
        name = str(name)
        where = f'cameras.{name}'
        if not NAME_RE.match(name):
            errors.append(f"camera name '{name}' must start with a letter and "
                          'contain only letters, digits and _')
            continue
        if name in seen:
            errors.append(f"camera name '{name}' is listed twice")
            continue
        seen.add(name)

        c = cams.get(name)
        if not isinstance(c, dict):
            errors.append(f'{where}: no settings found for this camera')
            continue

        conn = str(c.get('connection', USB)).strip().lower()
        if conn not in CONNECTIONS:
            errors.append(f"{where}.connection: '{conn}' is not one of {list(CONNECTIONS)}")
            continue

        url = str(c.get('url') or '').strip()
        preset = c.get('video_preset_group', -1)
        try:
            preset = int(preset)
        except (TypeError, ValueError):
            errors.append(f'{where}.video_preset_group must be an integer')
            preset = -1

        if conn == USB:
            if not url:
                serial = c.get('serial')
                if _empty(serial):
                    errors.append(f'{where}: usb camera needs `serial` (or `url`)')
                    continue
                try:
                    url = url_from_serial(serial, int(c.get('port') or USB_PORT))
                except ValueError as e:
                    errors.append(f'{where}.serial: {e}')
                    continue
            configs.append(CameraConfig(name, conn, url, video_preset_group=preset))

        else:  # COHN
            if not url:
                host = c.get('host')
                if _empty(host):
                    errors.append(f'{where}: cohn camera needs `host` (camera IP) or `url`')
                    continue
                url = f'https://{str(host).strip()}:{int(c.get("port") or COHN_PORT)}'
            if not url.startswith('https://'):
                errors.append(f'{where}: cohn URL must start with https:// (got {url})')
                continue
            missing = [k for k in ('username', 'password', 'cert_path') if _empty(c.get(k))]
            if missing:
                errors.append(f'{where}: cohn camera is missing {", ".join(missing)} '
                              '(normally set in the secrets YAML)')
                continue
            cert = os.path.expanduser(str(c['cert_path']))
            if not os.path.isfile(cert):
                errors.append(f'{where}.cert_path: file not found: {cert}')
                continue
            configs.append(CameraConfig(name, conn, url, str(c['username']),
                                        str(c['password']), cert, preset))

    if errors:
        raise ConfigError('\n'.join(errors))

    try:
        settings = Settings(
            cameras=configs,
            http_timeout=float(params.get('http_timeout', 5.0)),
            keep_alive_period=float(params.get('keep_alive_period', 3.0)),
            sync_camera_clocks=bool(params.get('sync_camera_clocks', False)),
            publish_events=bool(params.get('publish_events', True)),
        )
    except (TypeError, ValueError) as e:
        raise ConfigError(f'bad setting: {e}')
    if settings.http_timeout <= 0 or settings.keep_alive_period <= 0:
        raise ConfigError('http_timeout and keep_alive_period must be > 0')
    return settings


def unused_camera_entries(params):
    """Names under `cameras:` that are not in camera_names (likely typos)."""
    listed = {str(n) for n in (params.get('camera_names') or [])}
    return sorted(set((params.get('cameras') or {}).keys()) - listed)
