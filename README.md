# gopro_control

A ROS 2 package that starts and stops GoPro video recording over a wired USB connection and publishes the time recording started. You can use that timestamp to line the GoPro footage up with other ROS data, such as rosbags.

The package talks to the camera through the [Open GoPro](https://gopro.github.io/OpenGoPro/) HTTP API, which the camera serves over USB.

## What it does

When you run the `camera_control` node, it:

1. Enables wired USB control on the camera.
2. Starts recording.
3. Records the ROS clock time just after the start command succeeds.
4. Publishes that time once per second on `/camera_start_time`.
5. On shutdown (Ctrl+C), stops recording and disables wired USB control.

If the camera can't be reached at startup, the node logs `Camera not connected!` and exits.

### Published topics

| Topic | Type | Rate | Contents |
|---|---|---|---|
| `/camera_start_time` | `std_msgs/msg/Header` | 1 Hz | `stamp` = ROS time when recording started. The same value is sent every time. `frame_id` is empty. |

## Requirements

- ROS 2 with `rclpy` and `std_msgs` (developed against Jazzy)
- Python `requests`
- A GoPro that supports the Open GoPro HTTP API over USB (HERO9 or later), connected by USB cable

Install `requests` if you don't have it:

```bash
pip install requests
```

## Build

```bash
cd ~/ros2_ws/src
git clone https://github.com/ksanim/gopro_control.git
cd ~/ros2_ws
colcon build --packages-select gopro_control
source install/setup.bash
```

## Set the camera address

Over USB, the camera's address depends on its serial number:

```
http://172.2X.1YZ.51:8080
```

`X`, `Y` and `Z` are the last three digits of the serial number. For example, a serial ending in `487` gives `http://172.24.187.51:8080`.

The address is hardcoded at the top of [`wired_usb_camera_control_node.py`](gopro_control/gopro_control/wired_usb_camera_control_node.py):

```python
camera_url = "http://172.24.187.51:8080"
```

Change it to match your camera and rebuild.

To check the camera is reachable before you start the node:

```bash
curl "http://172.24.187.51:8080/gopro/camera/control/wired_usb?p=1"
```

A `{}` response means the camera is ready.

## Run

```bash
ros2 run gopro_control camera_control
```

In another terminal, check the start time:

```bash
ros2 topic echo /camera_start_time
```

Press **Ctrl+C** in the node's terminal to stop recording. The video is saved to the camera's SD card.

## Package layout

```
gopro_control/
├── package.xml
├── setup.py
├── setup.cfg
├── resource/gopro_control
└── gopro_control/
    ├── camera_class.py                    # GoPro class: thin wrapper over the Open GoPro HTTP endpoints
    └── wired_usb_camera_control_node.py   # ROS 2 node (entry point: camera_control)
```

### `GoPro` class

`camera_class.py` can also be used on its own, without ROS:

```python
from gopro_control.camera_class import GoPro

cam = GoPro("http://172.24.187.51:8080")
cam.enable_usb_control()
cam.start_record()
# ...
cam.stop_record()
cam.disable_usb_control()
```

| Method | HTTP request |
|---|---|
| `enable_usb_control()` | `GET /gopro/camera/control/wired_usb?p=1` |
| `start_record()` | `GET /gopro/camera/shutter/start` |
| `stop_record()` | `GET /gopro/camera/shutter/stop` |
| `disable_usb_control()` | `GET /gopro/camera/control/wired_usb?p=0` |

Each method has a 10-second timeout and raises an exception if the request fails.

## Limitations

- **Timing accuracy:** the published stamp is taken *after* the start command returns, so it trails the actual first frame by the HTTP round-trip plus the camera's own start-up delay. Measure this offset if you need sub-second sync.
- **Hardcoded address:** the camera URL is not yet a ROS parameter.
- **Undeclared dependency:** `requests` is not listed in `package.xml`, so `rosdep` won't install it for you.

## License

MIT
