#!/usr/bin/env python3
"""Multi-camera GoPro recording node, triggered by service calls.

Services (gopro_control_interfaces/srv/RecordTrigger):
    ~/start_recording   start all cameras
    ~/stop_recording    stop all cameras

Topic (gopro_control_interfaces/msg/RecordEvent, latched, optional):
    ~/record_events     one message per start/stop

All cameras come from parameters (YAML); see config/cameras.yaml.
The trigger time is read from the ROS clock as soon as the request arrives,
before any command is sent, so it is never later than a camera's real start.
"""

import signal
import threading
from concurrent.futures import ThreadPoolExecutor

import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, \
    ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

from builtin_interfaces.msg import Time
from gopro_control_interfaces.msg import RecordEvent
from gopro_control_interfaces.srv import RecordTrigger

from gopro_control.camera_config import ConfigError, parse_settings, \
    unused_camera_entries


def _short_error(exc):
    text = f'{type(exc).__name__}: {exc}'
    return text if len(text) <= 160 else text[:157] + '...'


class _Camera:
    """Runtime state for one camera."""

    def __init__(self, cfg, timeout):
        self.cfg = cfg
        self.name = cfg.name
        self.gopro = cfg.make_camera(timeout)
        self.online = False
        self.recording = False
        self.last_error = ''


class MultiCameraControl(Node):

    def __init__(self):
        super().__init__(
            'gopro_control',
            automatically_declare_parameters_from_overrides=True)

        params = self._params_as_dict()
        for extra in unused_camera_entries(params):
            self.get_logger().warn(
                f"cameras.{extra} is configured but not in camera_names; ignoring it")
        self.settings = parse_settings(params)  # raises ConfigError

        n = len(self.settings.cameras)
        self.cameras = [_Camera(c, self.settings.http_timeout)
                        for c in self.settings.cameras]
        # Separate pools: health checks can never occupy a trigger worker.
        self._control_pool = ThreadPoolExecutor(max_workers=n, thread_name_prefix='gopro_ctl')
        self._health_pool = ThreadPoolExecutor(max_workers=n, thread_name_prefix='gopro_hlth')
        self._record_lock = threading.Lock()
        self._recording = False

        for cam in self.cameras:
            self.get_logger().info(
                f'{cam.name}: {cam.cfg.connection} at {cam.gopro.url}')

        if self.settings.sync_camera_clocks:
            self.get_logger().warn(
                'sync_camera_clocks is set but not implemented yet; ignoring it')

        self._events_pub = None
        if self.settings.publish_events:
            qos = QoSProfile(depth=10,
                             reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self._events_pub = self.create_publisher(RecordEvent, '~/record_events', qos)

        services = ReentrantCallbackGroup()
        self.create_service(RecordTrigger, '~/start_recording', self._on_start,
                            callback_group=services)
        self.create_service(RecordTrigger, '~/stop_recording', self._on_stop,
                            callback_group=services)

        # Connect to every camera now (in parallel); offline ones are retried
        # by the health timer.
        list(self._health_pool.map(self._connect, self.cameras))
        online = sum(c.online for c in self.cameras)
        self.get_logger().info(
            f'Ready: {online}/{n} cameras online. Waiting for '
            f'{self.get_fully_qualified_name()}/start_recording')

        self.create_timer(self.settings.keep_alive_period, self._health_tick,
                          callback_group=MutuallyExclusiveCallbackGroup())

    # --- parameters -------------------------------------------------------

    def _params_as_dict(self):
        """Turn dotted parameter names into the nested dict camera_config expects."""
        nested = {}
        for full_name, param in self.get_parameters_by_prefix('').items():
            node = nested
            *parents, leaf = full_name.split('.')
            for p in parents:
                node = node.setdefault(p, {})
            node[leaf] = param.value
        return nested

    # --- connection / health ---------------------------------------------

    def _connect(self, cam):
        try:
            cam.gopro.enable_control()
            if cam.cfg.video_preset_group >= 0:
                cam.gopro.set_video_preset_group(cam.cfg.video_preset_group)
            cam.gopro.keep_alive()
        except Exception as e:  # noqa: BLE001 - report any transport error
            self._mark_offline(cam, e)
            return
        if not cam.online:
            self.get_logger().info(f'{cam.name}: online')
        cam.online = True
        cam.last_error = ''

    def _mark_offline(self, cam, exc):
        err = _short_error(exc)
        if cam.online or cam.last_error != err:
            self.get_logger().warn(f'{cam.name}: offline ({err})')
        cam.online = False
        cam.last_error = err

    def _check(self, cam):
        if not cam.online:
            self._connect(cam)
            return
        try:
            cam.gopro.keep_alive()
        except Exception as e:  # noqa: BLE001
            self._mark_offline(cam, e)

    def _health_tick(self):
        list(self._health_pool.map(self._check, self.cameras))

    # --- record trigger ---------------------------------------------------

    def _send(self, cam, start):
        """Runs in a worker thread. Returns (ok, ack_time, error)."""
        try:
            if start:
                cam.gopro.start_record()
            else:
                cam.gopro.stop_record()
        except Exception as e:  # noqa: BLE001
            return False, None, _short_error(e)
        ack = self.get_clock().now()
        cam.recording = start
        cam.online = True
        return True, ack, ''

    def _trigger(self, start, response):
        # First thing: the trigger time. Nothing is sent before this.
        t_trigger = self.get_clock().now()
        verb = 'start' if start else 'stop'

        with self._record_lock:
            if start and self._recording:
                response.success = False
                response.message = 'already recording; call stop_recording first'
                response.trigger_time = t_trigger.to_msg()
                return response

            # Send to all cameras at once so none waits on another.
            futures = [self._control_pool.submit(self._send, c, start) for c in self.cameras]
            results = [f.result() for f in futures]

            if start:
                self._recording = any(ok for ok, _, _ in results)
            else:
                self._recording = any(c.recording for c in self.cameras)

        names, oks, acks, parts, failures = [], [], [], [], []
        for cam, (ok, ack, err) in zip(self.cameras, results):
            names.append(cam.name)
            oks.append(ok)
            if ok:
                acks.append(ack.to_msg())
                parts.append(f'{cam.name} {(ack - t_trigger).nanoseconds / 1e6:.0f} ms')
            else:
                acks.append(Time())
                failures.append(f'{cam.name}: {err}')

        n_ok = sum(oks)
        summary = f'{verb}: {n_ok}/{len(oks)} cameras ok'
        if parts:
            summary += ' (' + ', '.join(parts) + ')'
        if failures:
            summary += '; FAILED ' + '; '.join(failures)

        log = self.get_logger().info if n_ok == len(oks) else self.get_logger().error
        log(summary)

        response.success = n_ok == len(oks)
        response.message = summary
        response.trigger_time = t_trigger.to_msg()
        response.camera_names = names
        response.camera_ok = oks
        response.ack_times = acks

        if self._events_pub is not None and n_ok > 0:
            msg = RecordEvent()
            msg.event = RecordEvent.START if start else RecordEvent.STOP
            msg.trigger_time = response.trigger_time
            msg.camera_names = names
            msg.camera_ok = oks
            msg.ack_times = acks
            self._events_pub.publish(msg)
        return response

    def _on_start(self, request, response):
        return self._trigger(True, response)

    def _on_stop(self, request, response):
        return self._trigger(False, response)

    # --- shutdown ---------------------------------------------------------

    def shutdown_cameras(self, timeout=2.0):
        """Stop any camera still recording, then hand control back (USB).

        Called after the ROS context may already be shut down, so it only
        does HTTP and logging (no clock, no publishing). A plain logger is
        used because the node's logger would try to publish to /rosout.
        Timeouts are capped so this finishes before `ros2 launch` escalates
        to SIGKILL.
        """
        log = rclpy.logging.get_logger('gopro_control_shutdown')

        def finish(cam):
            cam.gopro.timeout = min(cam.gopro.timeout, timeout)
            if cam.recording:
                try:
                    cam.gopro.stop_record()
                    cam.recording = False
                    log.info(f'{cam.name}: recording stopped')
                except Exception as e:  # noqa: BLE001
                    log.error(f'{cam.name}: could not stop recording ({_short_error(e)})')
            try:
                cam.gopro.disable_control()
            except Exception:  # noqa: BLE001 - camera may be unplugged already
                pass
            cam.gopro.close()

        list(self._control_pool.map(finish, self.cameras))
        self._control_pool.shutdown(wait=False)
        self._health_pool.shutdown(wait=False)


def main(args=None):
    rclpy.init(args=args)
    try:
        node = MultiCameraControl()
    except ConfigError as e:
        log = rclpy.logging.get_logger('gopro_control')
        log.fatal('Invalid camera configuration:')
        for line in str(e).splitlines():
            log.fatal(f'  {line}')
        if rclpy.ok():
            rclpy.shutdown()
        return 1

    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        rclpy.logging.get_logger('gopro_control_shutdown').info('Shutting down')
    finally:
        # Ctrl+C under `ros2 launch` often delivers SIGINT twice (terminal
        # process group + launch forwarding it). Don't let a second signal
        # abort the cleanup and leave cameras recording.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        node.shutdown_cameras()
        executor.shutdown()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
