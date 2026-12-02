# Published once per start/stop request (latched, TRANSIENT_LOCAL).
# trigger_time is taken when the service request arrives, before any command
# is sent, so it is never later than any camera's actual start/stop.

uint8 START=0
uint8 STOP=1

uint8 event
builtin_interfaces/Time trigger_time

# Per-camera results; all arrays have the same length and order.
string[] camera_names
bool[] camera_ok
builtin_interfaces/Time[] ack_times   # when each camera acknowledged (zero if failed)
