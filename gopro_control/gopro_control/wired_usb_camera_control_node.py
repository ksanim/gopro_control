#!/usr/bin/env python3

import rclpy
from rclpy.node import Node
import sys

from std_msgs.msg import Header
from gopro_control.camera_class import GoPro

# The socket address for USB connections is 172.2X.1YZ.51:8080 where XYZ are the last three digits of the camera's serial number.
camera_url = "http://172.24.187.51:8080"


class CameraControl(Node):

    def __init__(self, url):
        super().__init__('camera_control_node')
        self.get_logger().info('Initialize camera control node')

        try:
            self.gopro = GoPro(url)
            self.gopro.enable_usb_control()
            self.get_logger().info("Wired USB Control Enabled!")
        except:
            self.get_logger().warn('Camera not connected!')
            sys.exit(1)

        self.publisher_ = self.create_publisher(Header, 'camera_start_time',
                                                10)
        timer_period = 1  # seconds
        self.timer = self.create_timer(timer_period,
                                       self.camera_status_callback)

    def camera_status_callback(self):
        msg = Header()
        msg.stamp = self.current_time
        self.publisher_.publish(msg)
        # self.get_logger().info('Publishing: "%s"' % msg.data)


def main():
    rclpy.init()
    camera_control_node = CameraControl(camera_url)
    camera_control_node.gopro.start_record()
    camera_control_node.get_logger().info("Recording started successfully")

    camera_control_node.current_time = camera_control_node.get_clock().now(
    ).to_msg()

    try:
        rclpy.spin(camera_control_node)

    except SystemExit:
        camera_control_node.get_logger().info("Destroy camera control Node")

    except KeyboardInterrupt:
        camera_control_node.get_logger().info(
            "Keyboard Interrupt, shutting down\n")

    finally:
        # Destroy the node explicitly
        # (optional - otherwise it will be done automatically
        # when the garbage collector destroys the node object)

        camera_control_node.gopro.stop_record()
        camera_control_node.get_logger().info("Recording stopped")
        camera_control_node.gopro.disable_usb_control()
        camera_control_node.get_logger().info("Wired USB Control Disabled!")

    camera_control_node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
