import pytest

from gopro_control.camera_class import url_from_serial
from gopro_control.camera_config import ConfigError, parse_settings


def test_url_from_serial():
    assert url_from_serial('C3521324610794') == 'http://172.27.194.51:8080'
    assert url_from_serial('C3521324610737') == 'http://172.27.137.51:8080'
    assert url_from_serial('487') == 'http://172.24.187.51:8080'
    with pytest.raises(ValueError):
        url_from_serial('C35213246107AB')


def test_usb_cameras():
    s = parse_settings({
        'camera_names': ['GoPro1XAL', 'GoPro2XAL'],
        'http_timeout': 3,
        'cameras': {
            'GoPro1XAL': {'connection': 'usb', 'serial': 'C3521324610794', 'url': ''},
            'GoPro2XAL': {'connection': 'usb', 'url': 'http://127.0.0.1:8082'},
        },
    })
    assert [c.url for c in s.cameras] == ['http://172.27.194.51:8080', 'http://127.0.0.1:8082']
    assert s.http_timeout == 3.0
    assert s.publish_events and not s.sync_camera_clocks


def test_cohn_camera(tmp_path):
    cert = tmp_path / 'c.crt'
    cert.write_text('x')
    s = parse_settings({
        'camera_names': ['Cam'],
        'cameras': {'Cam': {'connection': 'cohn', 'host': '192.168.1.5', 'username': 'gopro',
                            'password': 'pw', 'cert_path': str(cert)}},
    })
    assert s.cameras[0].url == 'https://192.168.1.5:443'


@pytest.mark.parametrize('params, fragment', [
    ({}, 'camera_names is empty'),
    ({'camera_names': ['A'], 'cameras': {}}, 'no settings found'),
    ({'camera_names': ['A', 'A'], 'cameras': {'A': {'serial': '123'}}}, 'listed twice'),
    ({'camera_names': ['1bad'], 'cameras': {}}, 'must start with a letter'),
    ({'camera_names': ['A'], 'cameras': {'A': {'connection': 'wifi'}}}, 'not one of'),
    ({'camera_names': ['A'], 'cameras': {'A': {'connection': 'usb'}}}, 'needs `serial`'),
    ({'camera_names': ['A'], 'cameras': {'A': {'connection': 'cohn', 'host': '1.2.3.4'}}},
     'missing username, password, cert_path'),
    ({'camera_names': ['A'], 'cameras': {'A': {'connection': 'cohn', 'host': '1.2.3.4',
                                               'username': 'u', 'password': 'p',
                                               'cert_path': '/nonexistent.crt'}}},
     'file not found'),
])
def test_invalid(params, fragment):
    with pytest.raises(ConfigError, match=fragment):
        parse_settings(params)
