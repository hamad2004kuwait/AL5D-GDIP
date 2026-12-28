# Operation and troubleshooting

This guide explains how to set up and operate the AL5D robot and what to check if a problem occurs. Repeat the relevant commissioning checks if the arm is rewired, moved or recalibrated.

## Before starting

- Check the servo channel connections, LED polarity, supply ratings and common ground.
- Check the arm is securely mounted and the movement and drop areas are clear.
- Make sure the physical power disconnect is accessible.
- Verify the joint limits and gripper travel using small movements before running a complete sequence. Stop if a servo buzzes, stalls or moves unexpectedly.

## Controller settings

| Setting | Purpose |
|---|---|
| `PORT` | USB serial device path on the connected computer |
| `BAUD` | Serial baud rate (115200) |
| `DRY_RUN` | False for operation on the physical controller |
| `TEACH_HARDWARE_ENABLED` | Enables hardware teaching after commissioning |
| `TEACH_LIMITS` | Permitted pulse widths for individual joints |
| `GRIP_OPEN`, `GRIP_CLOSED` | Configured gripper endpoints |
| `MOVE_TIME`, `WAIT_TIME` | Movement duration and delay between arm joints |

The supplied project is configured for the physical robot. Check the port and calibration before running it on a different setup.

## Retrieving a key

Run `python GDIP_CODE.py` and choose Keyboard (1) or Microphone (2). Direct keyboard commands do not require internet access or an API key.

The arm moves to its starting position, approaches the selected key with the gripper open, closes the gripper, returns and releases the key. The LEDs indicate the current stage: red at the start, yellow during retrieval and green when the commanded routine finishes. Check the actual key release before starting another movement.

For voice control, use a clear request for one key at a time. Do not rely on the voice classifier to stop the robot in an emergency.

## Teaching a sequence

1. Select Teach Mode (3). Confirm the actual home position; this confirmation does not move the robot.
2. Move one joint at a time using its slider. Release the slider to send the command.
3. Operate the gripper using the dedicated buttons.
4. Record the path once the required position has been reached. Save the sequence under a suitable name.
5. Use Home Position to retrace the current session's movements, provided the path is clear.
6. Replay the saved sequence only from its recorded starting pose.

Stop cancels remaining queued commands. A command already sent to the controller may still finish. Use the appropriate physical disconnect if immediate intervention is needed.

## Common issues

| Problem | What to check |
|---|---|
| Serial connection fails | USB cable, controller power, correct port and whether other software is using it |
| Tkinter window does not open | Run `python -m tkinter` and check Python/Tk installation |
| A joint slider is locked | Check the minimum and maximum in `TEACH_LIMITS`; equal values lock the joint |
| Gripper does not open | Channel 5 wiring, configured opening pulse, physical obstruction and actual gripper position |
| Replay does not start | Check that the current pose matches the recorded starting pose |
| Voice control fails | API key, internet access, microphone permission and audio dependencies |
| Arm moves unexpectedly | Stop operation, disconnect power if required and check the physical setup before restarting |

## Finishing operation

Return the arm to a known safe position, quit the program and isolate power when required. If a movement was interrupted, establish the actual pose before sending further commands. Do not assume that the last command sent represents the physical position of the arm.
