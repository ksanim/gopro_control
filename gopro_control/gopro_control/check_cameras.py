#!/usr/bin/env python3
"""gopro_check: test that every configured camera is reachable.

Reads the same YAML files as the launch file, so run it before launching:

    ros2 run gopro_control gopro_check
    ros2 run gopro_control gopro_check --config my_cameras.yaml --secrets my_secrets.yaml
"""

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import requests
import yaml

from gopro_control.camera_class import COHN
from gopro_control.camera_config import ConfigError, parse_settings, \
    unused_camera_entries

NODE_KEYS = ('gopro_control', '/gopro_control', '/**')

USB_HINT = """\
    Check the USB link:
      - Camera on, cable plugged in, camera NOT in MTP/file-transfer mode.
      - `ip -4 -br addr | grep 172.2` should list an address in this camera's
        172.2X.1YZ.0/24 subnet (the camera hands it out by DHCP).
      - WSL2: set `networkingMode=mirrored` under [wsl2] in %UserProfile%\\.wslconfig
        and run `wsl --shutdown`; or attach it with usbipd
        (`usbipd attach --wsl --busid <id>` on Windows, then `sudo modprobe cdc_ncm`)."""

COHN_HINT = """\
    Check the COHN link:
      - Camera on and joined to the same router as this PC.
      - Its IP may have changed: rerun tools/provision_cohn.py (or check the
        router's DHCP list) and reserve the IP on the router.
      - 401 = wrong username/password; SSL error = wrong or expired cert
        (the COHN root CA is valid for 1 year)."""


def _deep_merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _load_params(path):
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    for key in NODE_KEYS:
        if key in data:
            return data[key].get('ros__parameters', {}) or {}
    raise ConfigError(f'{path}: no `gopro_control: ros__parameters:` section')


def _default_path(filename):
    try:
        from ament_index_python.packages import get_package_share_directory
        return os.path.join(get_package_share_directory('gopro_control'), 'config', filename)
    except Exception:  # noqa: BLE001 - not installed / not sourced
        return None


def _probe(cam_cfg, timeout):
    cam = cam_cfg.make_camera(timeout)
    try:
        cam.enable_control()
        state = cam.get_state()
        recording = bool(state.get('status', {}).get('10', 0))
        return True, 'reachable' + (' (currently RECORDING)' if recording else '')
    except requests.exceptions.SSLError as e:
        return False, f'TLS/certificate error: {e}'
    except requests.exceptions.HTTPError as e:
        code = e.response.status_code if e.response is not None else '?'
        if code == 401:
            return False, 'HTTP 401: wrong COHN username/password'
        return False, f'HTTP {code}: {e}'
    except requests.exceptions.RequestException as e:
        return False, f'{type(e).__name__}: {e}'
    finally:
        cam.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--config', default=_default_path('cameras.yaml'),
                    help='camera YAML (default: installed config/cameras.yaml)')
    ap.add_argument('--secrets', default=_default_path('cameras_secrets.yaml'),
                    help='secrets YAML (default: installed config/cameras_secrets.yaml, if present)')
    ap.add_argument('--timeout', type=float, default=None, help='override http_timeout')
    args = ap.parse_args(argv)

    if not args.config or not os.path.isfile(args.config):
        print(f'Config file not found: {args.config}', file=sys.stderr)
        return 2

    try:
        params = _load_params(args.config)
        if args.secrets and os.path.isfile(args.secrets):
            params = _deep_merge(params, _load_params(args.secrets))
            print(f'config : {args.config}\nsecrets: {args.secrets}\n')
        else:
            print(f'config : {args.config}\nsecrets: (none)\n')
        for extra in unused_camera_entries(params):
            print(f'warning: cameras.{extra} is not in camera_names; ignored')
        settings = parse_settings(params)
    except (ConfigError, OSError, yaml.YAMLError) as e:
        print(f'Invalid configuration:\n{e}', file=sys.stderr)
        return 2

    timeout = args.timeout or settings.http_timeout
    with ThreadPoolExecutor(max_workers=len(settings.cameras)) as pool:
        results = list(pool.map(lambda c: _probe(c, timeout), settings.cameras))

    all_ok = True
    for cfg, (ok, detail) in zip(settings.cameras, results):
        print(f'[{"OK" if ok else "FAIL"}] {cfg.name:<16} {cfg.connection:<4} {cfg.url:<32} {detail}')
        if not ok:
            all_ok = False
            print(COHN_HINT if cfg.connection == COHN else USB_HINT)
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
