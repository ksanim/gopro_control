from glob import glob

from setuptools import find_packages, setup

package_name = 'gopro_control'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='kris2',
    maintainer_email='kris2@cam.ac.uk',
    description='Start/stop recording on multiple GoPros (USB or Wi-Fi COHN) via ROS 2 services',
    license='MIT License',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'camera_control = gopro_control.wired_usb_camera_control_node:main',
            'multi_camera_control = gopro_control.multi_camera_control_node:main',
            'gopro_check = gopro_control.check_cameras:main',
        ],
    },
)
