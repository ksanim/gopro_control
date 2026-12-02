# gopro_control

ROS 2 packages that start and stop recording on several GoPro cameras at once, through a service call. Cameras can be connected by **USB** or over **Wi-Fi** (COHN, "Camera On the Home Network"), in any mix. Each call returns the **trigger time**, so you can line the GoPro footage up with other ROS data such as rosbags.

The node talks to the cameras through the [Open GoPro](https://gopro.github.io/OpenGoPro/) HTTP API. It targets ROS 2 **Humble** and also runs on Jazzy. It works on native Linux and on **WSL2**.

| Package | What it contains |
|---|---|
| `gopro_control` | The node, a camera check tool, the launch file and the YAML config |
| `gopro_control_interfaces` | The `RecordTrigger` service and `RecordEvent` message |

## How it works

The `multi_camera_control` node runs in the background and records only when a service is called:

1. On startup it reads the camera list from YAML and connects to each camera. A camera that's unplugged or off doesn't stop the node: it's logged as offline and retried every few seconds.
2. When you call `start_recording`, the node reads the ROS clock **before sending anything**, then sends the start command to **every camera in parallel**.
3. The service response carries that trigger time, plus each camera's result and the time it acknowledged.
4. It also publishes one `RecordEvent` message per start or stop, so the trigger time ends up in your rosbag. Humble's rosbag can't record service calls. Nothing is published between calls.
5. A keep-alive is sent to each camera every few seconds so it doesn't go to sleep.
6. On shutdown (Ctrl+C) the node stops any camera that's still recording and releases USB control.

### About the trigger time

`trigger_time` is never later than any camera's real start. Each camera begins recording only after it receives the command: a few ms later over USB, and tens to hundreds of ms over Wi-Fi, plus the camera's own start-up delay. The response reports each camera's acknowledgement time, so you can see this lag. For frame-accurate alignment across cameras, add a visual sync event at the start of each take, such as an LED flash or a clap.

## Requirements

- ROS 2 Humble (or Jazzy) with `rclpy`
- Python `requests` and `PyYAML` (`sudo apt install python3-requests python3-yaml`, or `rosdep install`)
- GoPro cameras that support Open GoPro. MAX 2 cameras need firmware v01.10.00 or later.

## Build

```bash
cd ~/ros2_ws/src
git clone https://github.com/ksanim/gopro_control.git
cd ~/ros2_ws
rosdep install --from-paths src/gopro_control --ignore-src -y
colcon build --packages-up-to gopro_control
source install/setup.bash
```

## Configure the cameras

All settings come from YAML. Nothing is hardcoded in the node. Start from [`gopro_control/config/cameras.yaml`](gopro_control/config/cameras.yaml). Copy it somewhere outside the workspace so a rebuild doesn't overwrite your edits:

```bash
mkdir -p ~/.gopro
cp src/gopro_control/gopro_control/config/cameras.yaml ~/.gopro/cameras.yaml
```

```yaml
gopro_control:
  ros__parameters:
    camera_names: ["GoPro1XAL", "GoPro2XAL"]   # any number of cameras
    http_timeout: 5.0          # seconds per HTTP request
    keep_alive_period: 3.0     # seconds between keep-alive / reconnect checks
    publish_events: true       # one RecordEvent per start/stop
    sync_camera_clocks: false  # reserved for future use (not implemented)
    cameras:
      GoPro1XAL:
        connection: "usb"
        serial: "C3521324610794"   # USB address is derived from the serial
      GoPro2XAL:
        connection: "cohn"
        host: "192.168.50.12"      # camera IP on your router
        port: 443
```

To add a camera, put its name in `camera_names` and add an entry under `cameras:`.

| Key (under `cameras.<name>`) | Used for | Meaning |
|---|---|---|
| `connection` | all | `usb` or `cohn` |
| `serial` | usb | Full serial number; the address is derived from it |
| `url` | all | Optional explicit base URL; overrides `serial` / `host` |
| `host`, `port` | cohn | Camera IP on the router, and port (default 443) |
| `username`, `password`, `cert_path` | cohn | COHN credentials; put these in the secrets file |
| `video_preset_group` | all | Preset group to switch to at startup. `-1` (the default) leaves the camera mode alone |

The node refuses to start if the config is invalid, and lists every problem it found.

### Finding the serial number

Use any of these:
- On the camera: **Preferences → About → Camera Info**
- The sticker inside the battery/side door, or the label on the box
- The GoPro Quik app: camera settings → Camera Info

Over USB, the camera's address is `http://172.2X.1YZ.51:8080`, where `XYZ` are the last 3 digits of the serial. For example, `C3521324610794` gives `http://172.27.194.51:8080`.

## Connect over USB

1. Plug the camera in and turn it on. Don't put it in MTP/file-transfer mode.
2. The camera acts as a USB network adapter and gives your PC an address on its own subnet. Check with:
   ```bash
   ip -4 -br addr | grep 172.2
   ```
3. Each USB camera gets its own subnet, so many cameras can be connected at once. Use a powered USB hub for more than two or three.

### On WSL2

The camera's network adapter appears on Windows, not inside WSL, unless one of these is set up:
- **Mirrored networking (recommended).** In `%UserProfile%\.wslconfig`:
  ```ini
  [wsl2]
  networkingMode=mirrored
  ```
  Then run `wsl --shutdown` and reopen WSL. The camera's `172.2X.1YZ.x` interface now shows up inside WSL, and nothing else needs to change.
- **usbipd (fallback).** On Windows, run `usbipd list`, then `usbipd bind --busid <id>` and `usbipd attach --wsl --busid <id>`. Then in WSL run `sudo modprobe cdc_ncm`.

## Connect over Wi-Fi (COHN)

With COHN, each camera joins your Wi-Fi router, and the node reaches it over HTTPS on that network. Many cameras can share one network.

> Open GoPro documents COHN for HERO12 and later. Before relying on it with other models, such as MAX 2, check it works on your camera.

What you need:
- A **WPA2-Personal** router or hotspot that both the cameras and the ROS PC are on. Campus and enterprise Wi-Fi (WPA2-Enterprise) won't work.
- A machine with Bluetooth for the one-time setup. On WSL, use Windows itself, because Bluetooth isn't available inside WSL.

### One-time setup per camera

Run [`tools/provision_cohn.py`](gopro_control/tools/provision_cohn.py) with native Python 3.11–3.13. It doesn't need ROS.

```bash
pip install open-gopro
python provision_cohn.py --name GoPro2XAL --serial C3521324610737 \
    --ssid LabRouter --wifi-password '********'
```

The tool:
1. Joins the camera to the router.
2. Creates the COHN certificate and saves it as `~/.gopro/GoPro2XAL_cohn.crt`.
3. Prints the YAML to paste into your config.

After that:
- Put `host` in `cameras.yaml`.
- Put `username`, `password` and `cert_path` in a **secrets file**. Start from [`cameras_secrets.example.yaml`](gopro_control/config/cameras_secrets.example.yaml); `cameras_secrets.yaml` and `*.crt` are git-ignored.
- **Reserve the camera's IP on the router** (DHCP reservation). Otherwise the IP can change and `host` will stop working. Rerunning the tool without `--ssid` prints the current IP.

The camera remembers COHN across reboots. The certificate is valid for **one year**. After that, rerun the tool with `--reprovision`.

## Run

Check that every camera is reachable:

```bash
ros2 run gopro_control gopro_check --config ~/.gopro/cameras.yaml --secrets ~/.gopro/cameras_secrets.yaml
```

Start the node (leave it running in a `tmux` pane or in the background):

```bash
ros2 launch gopro_control gopro_control.launch.py \
    config:=~/.gopro/cameras.yaml secrets:=~/.gopro/cameras_secrets.yaml
```

| Launch argument | Default | Meaning |
|---|---|---|
| `config` | installed `config/cameras.yaml` | Camera YAML |
| `secrets` | installed `config/cameras_secrets.yaml` | COHN credentials; skipped if the file doesn't exist |
| `respawn` | `true` | Restart the node if it exits |

Start and stop recording from any terminal or node:

```bash
ros2 service call /gopro_control/start_recording gopro_control_interfaces/srv/RecordTrigger
ros2 service call /gopro_control/stop_recording  gopro_control_interfaces/srv/RecordTrigger
```

Example response:

```
success=True, message='start: 2/2 cameras ok (GoPro1XAL 12 ms, GoPro2XAL 85 ms)',
trigger_time=..., camera_names=['GoPro1XAL', 'GoPro2XAL'], camera_ok=[True, True], ack_times=[...]
```

## Interfaces

### Services

`~/start_recording` and `~/stop_recording` both use `gopro_control_interfaces/srv/RecordTrigger`:

```
---
bool success                          # true if every camera acknowledged
string message                        # summary, including per-camera lag and errors
builtin_interfaces/Time trigger_time  # taken before any command was sent
string[] camera_names
bool[] camera_ok
builtin_interfaces/Time[] ack_times   # zero for cameras that failed
```

- Cameras that fail are reported in the response, and the others still record.
- Calling start while already recording is rejected. Call stop first.

### Topic

`~/record_events` uses `gopro_control_interfaces/msg/RecordEvent`, with QoS `RELIABLE` + `TRANSIENT_LOCAL`, depth 10. That means subscribers and `ros2 bag record` that start late still receive recent events.

```
uint8 START=0
uint8 STOP=1
uint8 event
builtin_interfaces/Time trigger_time
string[] camera_names
bool[] camera_ok
builtin_interfaces/Time[] ack_times
```

Exactly one message is published per start or stop call. Set `publish_events: false` to turn it off.

## Running at startup (optional)

To have the node start on login and restart if it crashes, create a systemd user service at `~/.config/systemd/user/gopro_control.service`:

```ini
[Unit]
Description=GoPro control node

[Service]
ExecStart=/bin/bash -c 'source /opt/ros/humble/setup.bash && source %h/ros2_ws/install/setup.bash && ros2 launch gopro_control gopro_control.launch.py config:=%h/.gopro/cameras.yaml secrets:=%h/.gopro/cameras_secrets.yaml'
KillSignal=SIGINT
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now gopro_control
```

On WSL2, systemd must be on: set `[boot] systemd=true` in `/etc/wsl.conf`.

## Testing without cameras

[`test/mock_gopro.py`](gopro_control/test/mock_gopro.py) is a fake camera server. It can serve plain HTTP like a USB camera, or HTTPS with Basic auth like COHN. Run one per port, and point `url` (USB) or `host`/`port` (COHN) at `127.0.0.1`:

```bash
python3 src/gopro_control/gopro_control/test/mock_gopro.py --port 18081 --name cam1
```

Unit tests for config parsing:

```bash
cd src/gopro_control/gopro_control && python3 -m pytest test/
```

## Package layout

```
gopro_control/                           repo root
├── gopro_control_interfaces/            msg/RecordEvent.msg, srv/RecordTrigger.srv
└── gopro_control/
    ├── config/cameras.yaml              camera configuration
    ├── config/cameras_secrets.example.yaml
    ├── launch/gopro_control.launch.py
    ├── gopro_control/
    │   ├── multi_camera_control_node.py the node (entry point: multi_camera_control)
    │   ├── camera_class.py              GoPro HTTP client (USB + COHN), no ROS dependency
    │   ├── camera_config.py             YAML validation, shared by the node and gopro_check
    │   ├── check_cameras.py             gopro_check tool
    │   └── wired_usb_camera_control_node.py   original single-camera node (camera_control)
    ├── tools/provision_cohn.py          one-time COHN setup (runs outside ROS)
    └── test/                            mock camera server and unit tests
```

### Using `GoPro` without ROS

```python
from gopro_control.camera_class import GoPro, url_from_serial

cam = GoPro(url_from_serial('C3521324610794'), name='GoPro1XAL')
cam.enable_control()
cam.start_record()
cam.stop_record()
cam.disable_control()
```

## License

MIT
