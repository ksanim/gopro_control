from setuptools import find_packages, setup

package_name = 'gopro_control'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='kris2',
    maintainer_email='kris2@cam.ac.uk',
    description='A package to control GoPro recording using wired USB',
    license='MIT License',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'camera_control = gopro_control.wired_usb_camera_control_node:main',
        ],
    },
)
