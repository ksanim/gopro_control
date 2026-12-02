"""Start the multi-camera GoPro node from YAML.

    ros2 launch gopro_control gopro_control.launch.py
    ros2 launch gopro_control gopro_control.launch.py config:=/path/cameras.yaml secrets:=/path/secrets.yaml
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, LogInfo, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def _make_node(context):
    config = os.path.expanduser(LaunchConfiguration('config').perform(context))
    secrets = os.path.expanduser(LaunchConfiguration('secrets').perform(context))
    respawn = LaunchConfiguration('respawn').perform(context).lower() in ('1', 'true', 'yes')

    if not os.path.isfile(config):
        raise RuntimeError(f'gopro_control: config file not found: {config}')
    params = [config]
    actions = [LogInfo(msg=f'gopro_control config: {config}')]
    if secrets and os.path.isfile(secrets):
        params.append(secrets)
        actions.append(LogInfo(msg=f'gopro_control secrets: {secrets}'))
    else:
        actions.append(LogInfo(msg='gopro_control secrets: none (only needed for COHN cameras)'))

    actions.append(Node(
        package='gopro_control',
        executable='multi_camera_control',
        name='gopro_control',
        output='screen',
        parameters=params,
        respawn=respawn,
        respawn_delay=5.0,
    ))
    return actions


def generate_launch_description():
    share = get_package_share_directory('gopro_control')
    return LaunchDescription([
        DeclareLaunchArgument(
            'config', default_value=os.path.join(share, 'config', 'cameras.yaml'),
            description='Camera configuration YAML'),
        DeclareLaunchArgument(
            'secrets', default_value=os.path.join(share, 'config', 'cameras_secrets.yaml'),
            description='COHN credentials YAML (optional; skipped if missing)'),
        DeclareLaunchArgument(
            'respawn', default_value='true',
            description='Restart the node if it exits'),
        OpaqueFunction(function=_make_node),
    ])
