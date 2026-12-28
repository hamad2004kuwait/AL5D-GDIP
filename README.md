# AL5D – AI-Assisted Robotic Key Retrieval

**Group Design and Implementation Project (GDIP) | BEng Electrical and Electronic Engineering | UWE Bristol | 2026–27**

![Python](https://img.shields.io/badge/Python-3-blue) ![Controller](https://img.shields.io/badge/Controller-SSC--32U-blue) ![Interface](https://img.shields.io/badge/Interface-Tkinter-blue)

## Overview

This project uses a Lynxmotion AL5D robotic arm to retrieve keys from three different locations. The aim was to make the robot accessible through three methods of control: a keyboard, spoken commands and a graphical interface for teaching new movements.

The arm is controlled by an SSC-32U servo controller connected to a computer over USB. A Python program handles the user input and sends the appropriate pulse-width commands to the servo controller. Once a key has been selected, the robot approaches it, closes the gripper, returns and releases the key. Three LEDs indicate the current stage of the operation.

The electrical and software implementation covers the servo wiring, controller communication, joint calibration, movement routines, status indication and user interfaces.

## Main features

| Mode | Description |
|---|---|
| Keyboard | Select Key A, B or C directly, or enter a natural-language request. |
| Microphone | Request a key using speech. The application transcribes and classifies the request. |
| Teach Mode | Adjust individual joints, open and close the gripper, record movements and save sequences for replay. |

The program also checks servo commands before sending them, stores taught movements in a JSON file and automatically opens the gripper at the end of a retrieval.

## System architecture

```mermaid
flowchart TD
    K[Keyboard] --> C[Command routing]
    M[Microphone] --> S[Speech transcription]
    S --> A[AI request classifier]
    A --> C
    C --> P[Predefined retrieval sequence]
    T[Tkinter Teach Mode] --> V[Joint and sequence validation]
    T <--> J[(Saved sequences)]
    P --> H[SSC-32U serial interface]
    V --> H
    H --> R[Six servo channels]
    H --> L[Status LEDs]
```

The AI is used to interpret a request, not to calculate servo positions. Once a supported action has been identified, the program runs a predefined movement sequence. Keeping these functions separate makes the robot easier to test and prevents the AI from directly generating motor commands.

The application records commanded pulse widths rather than measured joint angles. Each servo has its own internal position control, but there is no independent joint-angle feedback to the Python program.

## Electrical configuration

### SSC-32U channel allocation

| Channel | Connected component |
|---|---|
| 0 | Base |
| 1 | Shoulder |
| 2 | Elbow |
| 3 | Wrist pitch |
| 4 | Wrist rotation |
| 5 | Gripper |
| 28 | Yellow LED |
| 29 | Red LED |
| 31 | Green LED |

The controller communicates at **115200 baud**. The automatic retrieval routine uses a movement duration of 1000 ms and an additional 0.5 s delay between arm joint commands.

The servos require a suitable power supply, and the electrical connections must have a common ground as specified by the controller documentation. The USB connection is used for communication; it is not a suitable supply for the servo loads.

### Joint calibration

The values below are the pulse widths configured in the final source code (µs).

| Position | Base | Shoulder | Elbow | Wrist | Wrist rotation |
|---|---:|---:|---:|---:|---:|
| Home | 1500 | 1500 | 1500 | 1500 | 1500 |
| Key A | 1325 | 1370 | 1260 | 1820 | 1500 |
| Key B | 1470 | 1370 | 1260 | 1820 | 1500 |
| Key C | 1570 | 1370 | 1260 | 1820 | 1500 |

The gripper is controlled separately, with 500 µs for opening and 2500 µs for closing. Wrist rotation remains fixed at 1500 µs in the supplied calibration, including Teach Mode. The other teaching ranges are defined in `TEACH_LIMITS`.

These values are specific to the project arm. If the arm is reassembled or recalibrated, verify its mechanical travel and gripper endpoints before using the automatic sequences.

## Installation

The application was designed to run on macOS. From the repository directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m tkinter
```

The last command checks that Tkinter is installed and can open a window. Close the window before continuing. Voice input also requires microphone permissions and a working PortAudio installation. Spoken responses use the macOS `say` command.

Connect the SSC-32U over USB and identify its serial device:

```bash
ls /dev/cu.*
```

Update `PORT` in the Python file to match your controller. The supplied path belongs to the original setup and may be different on another computer. Close any other program that is using the same serial port.

Voice input and natural-language requests require an OpenAI API key. Set the `OPENAI_API_KEY` environment variable or enter the key at the application's hidden prompt. Do not store a real API key in the repository. Direct A/B/C commands and Teach Mode do not require one.

## Running the robot

```bash
python GDIP_CODE.py
```

### Option 1 – Keyboard

Enter `A`, `B` or `C` to retrieve the corresponding key. Enter `Q` to exit. The LED status shows which part of the routine is taking place.

| LED | Stage |
|---|---|
| Red | Moving to the starting position |
| Yellow | Picking, returning and releasing the key |
| Green | Routine completed / ready |

Always check that the key has actually been released before beginning another task.

### Option 2 – Microphone

Press Enter and speak a clear request, such as “Retrieve Key B”. The program records five seconds of audio, transcribes the speech and classifies the request before carrying out the selected action.

### Option 3 – Teach Mode

1. Confirm the robot is physically in the home position and the workspace is clear.
2. Use the sliders to adjust the joints. Releasing a slider sends the command.
3. Use the Open Gripper and Close Gripper buttons when needed.
4. Record the movement path with Record Position and save it under a name.
5. Use Home Position to retrace the current session's path if it is safe to do so.
6. Select Replay Sequence and enter the name of a saved sequence.

The saved data is stored in `taught_positions.json`. Each sequence includes its starting position and the single-joint movements used to reach the recorded position. Replay requires the starting pose to match. The Stop button cancels remaining queued movements; it does not disconnect motor power.

See the [operation guide](docs/OPERATION.md) for further setup and troubleshooting.

## Verification and validation

We tested the robot as a complete system during the practical development and final demonstration. Keyboard control, microphone control and Teach Mode were demonstrated on the physical arm. We also invited someone outside the development team to operate the robot as part of the user validation.

The controller has a separate automated test suite covering command formatting, servo input checks, LED states, A/B/C retrieval, final gripper release, AI request handling and saved movement sequences.

**Latest software verification, 28 December 2026: 60 tests passed, 0 failed.**

To repeat these checks without connecting the robot:

```bash
python -m pip install -r requirements-dev.txt
python -m py_compile GDIP_CODE.py
python -m pytest -q
```

The tests use recorded serial commands and controlled API responses rather than real motor movement or live API calls. The physical checks and user trial are separate from the software test run.

- [Verification and validation record](docs/VERIFICATION.md)
- [Final software test results](docs/test-results.txt)

A GitHub Actions workflow is included to repeat the syntax and software tests on pushes and pull requests.

## Repository layout

```text
GDIP_CODE.py                 Main controller application
README.md                    Project overview and setup
requirements.txt             Application dependencies
requirements-dev.txt         Test dependencies
taught_positions.json        Saved movement sequence
tests/test_controller.py     Automated regression tests
docs/OPERATION.md            Operation and troubleshooting
docs/VERIFICATION.md         Verification and validation record
docs/test-results.txt        Software test execution record
.github/workflows/ci.yml     Continuous integration
.gitignore                   Excluded local and credential files
```

## Limitations

The robot does not independently measure joint position or detect collisions. The configured limits help restrict the commands but do not guarantee a clear movement path. The operator must supervise the arm, keep the working area clear and have access to a suitable physical power disconnect.

Microphone operation depends on an internet connection and the accuracy of speech recognition and request classification. AI classification is not a safety interlock. Direct keyboard commands are available without the external AI service.

## Project information

Developed for the Group Design and Implementation Project at UWE Bristol. This repository documents the electrical and software implementation of the robotic arm. Group members should agree on attribution and licensing before publishing jointly owned or third-party material.
