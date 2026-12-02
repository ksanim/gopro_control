"""Thin HTTP client for one GoPro, over wired USB or Wi-Fi COHN.

Both transports use the same Open GoPro HTTP commands; only the base URL,
TLS and authentication differ:

    usb   http://172.2X.1YZ.51:8080       (XYZ = last 3 digits of the serial)
    cohn  https://<camera-ip>:443         (Basic auth + camera's root CA cert)

This module has no ROS dependency, so it can be used from plain Python.
"""

import datetime
import ssl
import threading

import requests
from requests.adapters import HTTPAdapter

USB = 'usb'
COHN = 'cohn'
CONNECTIONS = (USB, COHN)

USB_PORT = 8080
COHN_PORT = 443


def url_from_serial(serial, port=USB_PORT):
    """Return the wired-USB base URL for a camera serial number.

    The camera's USB address is 172.2X.1YZ.51, where XYZ are the last three
    digits of the serial. Example: 'C3521324610794' -> http://172.27.194.51:8080
    """
    digits = str(serial).strip()[-3:]
    if len(digits) != 3 or not digits.isdigit():
        raise ValueError(
            f"serial '{serial}' must end in 3 digits to derive the USB address")
    x, y, z = digits
    return f'http://172.2{x}.1{y}{z}.51:{port}'


class _CohnTLSAdapter(HTTPAdapter):
    """Verify against the camera's COHN root CA.

    Python >= 3.13 enables VERIFY_X509_STRICT / PARTIAL_CHAIN by default and
    the camera's certificate chain fails those checks; the Open GoPro SDK
    clears them the same way.
    """

    def __init__(self, cafile, **kwargs):
        self._context = ssl.create_default_context(cafile=cafile)
        self._context.verify_flags &= ~getattr(ssl, 'VERIFY_X509_STRICT', 0)
        self._context.verify_flags &= ~getattr(ssl, 'VERIFY_X509_PARTIAL_CHAIN', 0)
        super().__init__(**kwargs)

    def init_poolmanager(self, *args, **kwargs):
        kwargs['ssl_context'] = self._context
        return super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, *args, **kwargs):
        kwargs['ssl_context'] = self._context
        return super().proxy_manager_for(*args, **kwargs)


class GoPro:
    """One camera.

    Two independent HTTP sessions are kept so a slow health check never
    delays a record trigger:
      * control session: shutter start/stop, disable control
      * health session:  keep-alive, state, enable control, mode changes
    Each session is guarded by its own lock (requests.Session is not
    guaranteed thread-safe).
    """

    def __init__(self, url, name='gopro', connection=USB, timeout=10.0,
                 username=None, password=None, cert_path=None):
        if connection not in CONNECTIONS:
            raise ValueError(f"connection must be one of {CONNECTIONS}, got '{connection}'")
        self.GOPRO_BASE_URL = url.rstrip('/')  # name kept for backward compatibility
        self.name = name
        self.connection = connection
        self.timeout = timeout
        self._control = self._make_session(username, password, cert_path)
        self._health = self._make_session(username, password, cert_path)
        self._control_lock = threading.Lock()
        self._health_lock = threading.Lock()

    @property
    def url(self):
        return self.GOPRO_BASE_URL

    def _make_session(self, username, password, cert_path):
        s = requests.Session()
        s.trust_env = False  # never route camera traffic through an http(s)_proxy
        if self.connection == COHN:
            s.auth = (username, password)
            if cert_path:
                s.mount('https://', _CohnTLSAdapter(cert_path))
        return s

    def _get(self, path, params=None, health=False):
        session, lock = ((self._health, self._health_lock) if health
                         else (self._control, self._control_lock))
        with lock:
            response = session.get(self.GOPRO_BASE_URL + path, params=params,
                                   timeout=self.timeout)
        response.raise_for_status()
        return response

    # --- control ----------------------------------------------------------

    def enable_control(self):
        """Take control of the camera. Only needed (and only sent) over USB."""
        if self.connection == USB:
            self._get('/gopro/camera/control/wired_usb', {'p': '1'}, health=True)

    def disable_control(self):
        """Give control back to the camera UI. Only sent over USB."""
        if self.connection == USB:
            self._get('/gopro/camera/control/wired_usb', {'p': '0'})

    def start_record(self):
        self._get('/gopro/camera/shutter/start')

    def stop_record(self):
        self._get('/gopro/camera/shutter/stop')

    # --- health / state ---------------------------------------------------

    def keep_alive(self):
        """Stop the camera from going to sleep; also keeps the connection warm."""
        self._get('/gopro/camera/keep_alive', health=True)

    def get_state(self):
        return self._get('/gopro/camera/state', health=True).json()

    def is_encoding(self):
        """True if the camera is currently recording (status 10)."""
        return bool(self.get_state().get('status', {}).get('10', 0))

    def set_video_preset_group(self, group_id):
        """Switch preset group (e.g. video). IDs are model-specific: query
        /gopro/camera/presets/get to find the right one for your camera."""
        self._get('/gopro/camera/presets/set_group', {'id': str(int(group_id))},
                  health=True)

    def set_date_time(self, when=None):
        """Set the camera clock (hook for future clock sync; not used yet).

        `when` is a timezone-aware datetime; defaults to the host's local time.
        """
        when = when or datetime.datetime.now().astimezone()
        offset = when.utcoffset() or datetime.timedelta(0)
        dst = when.dst() or datetime.timedelta(0)
        self._get('/gopro/camera/set_date_time', {
            'date': f'{when.year}_{when.month}_{when.day}',
            'time': f'{when.hour}_{when.minute}_{when.second}',
            'tzone': str(int((offset - dst).total_seconds() // 60)),
            'dst': '1' if dst else '0',
        }, health=True)

    # --- backward-compatible names (used by wired_usb_camera_control_node) --

    def enable_usb_control(self):
        self._get('/gopro/camera/control/wired_usb', {'p': '1'})

    def disable_usb_control(self):
        self._get('/gopro/camera/control/wired_usb', {'p': '0'})

    def close(self):
        self._control.close()
        self._health.close()
