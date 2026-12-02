import sys
import time
import argparse

import requests

# GOPRO_BASE_URL = "http://172.24.187.51:8080"

class GoPro:

    def __init__(self, url):
        self.GOPRO_BASE_URL = url

    def enable_usb_control(self):

        #%% Enable wired USB control

        # Build the HTTP GET request
        wired_usb_control = self.GOPRO_BASE_URL + "/gopro/camera/control/wired_usb"
        # {"p":"0"} disables wired usb control. {"p":"1"} enables wired usb control
        querystring = {"p":"1"}
        # Send the GET request and retrieve the response
        response = requests.get(wired_usb_control, params=querystring, timeout=10)
        # Check for errors (if an error is found, an exception will be raised)
        response.raise_for_status()

    def start_record(self):

        #%% Start Recording

        # Build the HTTP GET request
        shutter_on_url = self.GOPRO_BASE_URL + "/gopro/camera/shutter/start"
        # print("Turning the shutter on: sending ", shutter_on_url)
        # Send the GET request and retrieve the response
        response = requests.get(shutter_on_url, timeout=10)
        # Check for errors (if an error is found, an exception will be raised)
        response.raise_for_status()
        

        #%% Keep recording for specified amount of time

        # time.sleep(30)

    def stop_record(self):

        #%% Stop Recording

        # Build the HTTP GET request
        shutter_off_url = self.GOPRO_BASE_URL + "/gopro/camera/shutter/stop"
        # print("Turning the shutter off: sending", shutter_off_url)
        # Send the GET request and retrieve the response
        response = requests.get(shutter_off_url, timeout=10)
        # Check for errors (if an error is found, an exception will be raised)
        response.raise_for_status()
        # self.get_logger().info("Command sent successfully")

    def disable_usb_control(self):

        #%% Disable wired USB control

        # Build the HTTP GET request
        wired_usb_control = self.GOPRO_BASE_URL + "/gopro/camera/control/wired_usb"
        # {"p":"0"} disables wired usb control. {"p":"1"} enables wired usb control
        querystring = {"p":"0"}
        # Send the GET request and retrieve the response
        response = requests.get(wired_usb_control, params=querystring, timeout=10)
        # Check for errors (if an error is found, an exception will be raised)
        response.raise_for_status()
        # self.get_logger().info("Wired USB Control disabled")
