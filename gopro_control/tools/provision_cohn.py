#!/usr/bin/env python3
"""Provision GoPro COHN (Camera On the Home Network) and print gopro_control config.

Run this ONCE per camera on a machine with Bluetooth: Windows (native Python,
not WSL), macOS or Linux. It does not need ROS.

    pip install open-gopro            # needs Python 3.11-3.13
    python provision_cohn.py --name GoPro2XAL --serial C3521324610737 \
        --ssid LabRouter --wifi-password '********'

What it does:
  1. Finds the camera over Bluetooth (by the last 4 digits of its serial).
  2. Joins it to your Wi-Fi router (WPA2-Personal; campus/enterprise Wi-Fi
     will not work) and creates the COHN certificate.
  3. Saves the root CA as <out-dir>/<name>_cohn.crt.
  4. Prints the YAML to paste into cameras.yaml and cameras_secrets.yaml.

The camera remembers COHN across reboots. Re-run with --reprovision only if
the cert expires (1 year), you change routers, or you want new credentials.
Running it without --ssid on an already provisioned camera just prints the
current IP and credentials (useful if the IP changed).
"""

import argparse
import asyncio
import sys
from pathlib import Path


async def provision(args):
    try:
        from open_gopro import WirelessGoPro
        from returns.pipeline import is_successful
    except ImportError:
        sys.exit('open-gopro is not installed: pip install open-gopro (Python 3.11-3.13)')

    identifier = args.serial.strip()[-4:]
    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f'Connecting to GoPro ...{identifier} over Bluetooth '
          '(wake the camera and keep it close) ...')
    async with WirelessGoPro(
        target=identifier,
        interfaces={WirelessGoPro.Interface.BLE},
        cohn_db=out_dir / 'cohn_db.json',
    ) as gopro:
        needs_setup = args.reprovision or not await gopro.cohn.is_configured
        if needs_setup:
            if not (args.ssid and args.wifi_password):
                sys.exit('COHN is not set up on this camera: pass --ssid and --wifi-password')
            print(f"Joining camera to Wi-Fi '{args.ssid}' ...")
            result = await gopro.access_point.connect(args.ssid, args.wifi_password)
            if not is_successful(result):
                sys.exit(f"Camera could not join '{args.ssid}': {result.failure()!r}")
            print('Creating COHN certificate (can take up to a minute) ...')
            result = await gopro.cohn.configure(force_reprovision=True)
        else:
            print('COHN already configured; reading current details ...')
            result = await gopro.cohn.configure(force_reprovision=False)
        if not is_successful(result):
            sys.exit(f'COHN setup failed: {result.failure()!r}')

        creds = gopro.cohn.credentials
        if not creds or not creds.ip_address:
            sys.exit('Camera did not report COHN credentials / IP; try again with --reprovision')

    cert_path = out_dir / f'{args.name}_cohn.crt'
    cert_path.write_text(creds.certificate)
    try:
        cert_path.chmod(0o600)
    except OSError:
        pass

    print(f'\nCertificate saved to: {cert_path}')
    print('\n# ---- cameras.yaml (under cameras:) ----')
    print(f'      {args.name}:\n'
          f'        connection: "cohn"\n'
          f'        host: "{creds.ip_address}"\n'
          f'        port: 443\n'
          f'        video_preset_group: -1')
    print('\n# ---- cameras_secrets.yaml (under cameras:) ----')
    print(f'      {args.name}:\n'
          f'        username: "{creds.username}"\n'
          f'        password: "{creds.password}"\n'
          f'        cert_path: "<path to {cert_path.name} on the ROS machine>"')
    print('\nCopy the .crt to the ROS machine (e.g. ~/.gopro/). If this ran on Windows,\n'
          f'WSL can read it at /mnt/c/... . Then test with:\n'
          f"  curl --cacert {cert_path.name} -u '{creds.username}:<password>' "
          f'https://{creds.ip_address}/gopro/camera/state\n'
          'Tip: reserve this IP for the camera in your router so it does not change.')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--name', required=True, help='camera name used in cameras.yaml, e.g. GoPro2XAL')
    ap.add_argument('--serial', required=True, help='full serial number, e.g. C3521324610737')
    ap.add_argument('--ssid', help='Wi-Fi network for the camera to join')
    ap.add_argument('--wifi-password', help='password of that Wi-Fi network')
    ap.add_argument('--reprovision', action='store_true',
                    help='clear and recreate COHN even if already configured')
    ap.add_argument('--out-dir', default='~/.gopro', help='where to save the certificate')
    asyncio.run(provision(ap.parse_args()))


if __name__ == '__main__':
    main()
