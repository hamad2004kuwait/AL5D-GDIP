import os
import time
import wave
import tempfile
import subprocess
import re
import json
from pathlib import Path
from getpass import getpass

# ==================== ROBOT SETTINGS ====================

PORT = "/dev/cu.usbserial-A10LLRB7"
BAUD = 115200
DRY_RUN = False
MOVE_TIME = 1000
WAIT_TIME = 0.5

# Joint order: Base, Shoulder, Elbow, Wrist, Wrist Rotate

A_START = [1500, 1500, 1500, 1500, 1500]
A_PICK = [1325, 1370, 1260, 1820, 1500]
A_RETURN = [1500, 1500, 1500, 1500, 1500]

B_START = [1500, 1500, 1500, 1500, 1500]
B_PICK = [1470, 1370, 1260, 1820, 1500]
B_RETURN = [1500, 1500, 1500, 1500, 1500]

C_START = [1500, 1500, 1500, 1500, 1500]
C_PICK = [1570, 1370, 1260, 1820, 1500]
C_RETURN = [1500, 1500, 1500, 1500, 1500]

KEYS = {
    "A": (A_START, A_PICK, A_RETURN),
    "B": (B_START, B_PICK, B_RETURN),
    "C": (C_START, C_PICK, C_RETURN)
}

GRIP_OPEN = 500
GRIP_CLOSED = 2500

GREEN_LED = 31
RED_LED = 29
YELLOW_LED = 28
LED_ACTIVE_HIGH = True

JOINTS = ["Base", "Shoulder", "Elbow", "Wrist",
          "Wrist Rotate", "Gripper"]

# ==================== TEACH SETTINGS ====================

TEACH_FILE = Path(__file__).resolve().parent / "taught_positions.json"
MAX_MOVEMENTS = 500
TEACH_HARDWARE_ENABLED = True
HOME = [1500, 1500, 1500, 1500, 1500, GRIP_OPEN]

# Provisional teaching ranges; verify mechanically.
TEACH_LIMITS = {
    0: (1325, 1570),
    1: (1370, 1500),
    2: (1260, 1500),
    3: (1500, 1820),
    4: (1500, 1500),
    5: (500, 2500)
}

# ==================== AI ASSISTANT ====================

def connect_ai():
    from openai import OpenAI
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        key = getpass("OpenAI API key: ").strip()
    if not key:
        raise SystemExit("No API key entered.")
    return OpenAI(api_key=key, timeout=40, max_retries=0)


def speak(message):
    print("\nASSISTANT:", message)
    try:
        subprocess.run(["say", str(message)], check=False)
    except OSError:
        pass


def listen(client):
    import sounddevice as sd

    input("\nPress ENTER to begin recording...")
    rate = int(sd.query_devices(kind="input")["default_samplerate"])

    print("Recording for 5 seconds...")
    audio = sd.rec(5 * rate, samplerate=rate,
                   channels=1, dtype="int16")
    sd.wait()

    if not audio.any():
        return ""

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp:
        filename = temp.name

    try:
        with wave.open(filename, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(audio.tobytes())

        with open(filename, "rb") as file:
            result = client.audio.transcriptions.create(
                model="gpt-4o-mini-transcribe", file=file
            )

        text = result.text.strip()
        print("YOU SAID:", text)
        return text

    finally:
        if os.path.exists(filename):
            os.remove(filename)


def named_keys(text):
    text = text.lower()
    found = set(re.findall(r"\bkey\s+([a-z])\b", text))

    for word, letter in [("first", "a"), ("second", "b"), ("third", "c")]:
        if re.search(rf"\b{word}\s+key\b", text):
            found.add(letter)

    return {letter.upper() for letter in found}


def ask_ai(client, instruction):
    text = instruction.strip().lower()
    keys = named_keys(text)

    if not text or re.search(
        r"\b(do not|don't|dont|never|not|cancel|stop)\b", text
    ):
        return "INVALID"

    if len(keys) > 1 or keys - set(KEYS):
        return "INVALID"

    if re.search(
        r"\b(?:all|both|every)\s+(?:three\s+)?keys\b"
        r"|\bkey\s+[abc]\s*(?:,|and|or)\s*[abc]\b", text
    ):
        return "INVALID"

    response = client.responses.create(
        model="gpt-4.1-mini",
        instructions="""
        Classify requests for an AL5D key retrieval robot.
        Return exactly A, B, C, CHAT or INVALID.
        A/B/C: Explicit request to retrieve the named key.
        First, second and third keys mean A, B and C.
        CHAT: General conversation.
        INVALID: Ambiguous, multiple or unsupported requests.
        Never move for hypothetical, negated, conditional
        or quoted requests. Never infer an unspecified key.
        Never generate servo commands.
        """,
        input=instruction
    )

    action = response.output_text.strip().upper()

    if action in KEYS:
        if keys != {action} or re.search(
            r"\b(if|imagine|suppose|hypothetically|what would|what happens)\b",
            text
        ):
            return "INVALID"

    return action if action in {"A", "B", "C", "CHAT", "INVALID"} else "INVALID"


def chat(client, question):
    response = client.responses.create(
        model="gpt-4.1-mini",
        instructions="""
        You are a friendly AL5D robot voice assistant.
        Give short, natural answers.
        Never generate motor commands or claim unexecuted movement.
        """,
        input=question
    )
    speak(response.output_text.strip())


# ==================== HARDWARE CONTROL ====================

def send(robot, command):
    if robot is None:
        if not DRY_RUN:
            raise RuntimeError("Robot not connected.")
        print("SIMULATION:", command.strip())
        return

    payload = command.encode("ascii")
    if robot.write(payload) != len(payload):
        raise OSError("Incomplete serial write.")
    robot.flush()


def leds(robot, status):
    on = "H" if LED_ACTIVE_HIGH else "L"
    off = "L" if LED_ACTIVE_HIGH else "H"

    channels = {
        "GREEN": GREEN_LED,
        "RED": RED_LED,
        "YELLOW": YELLOW_LED
    }

    for channel in channels.values():
        send(robot, f"#{channel}{off}\r")

    if status != "OFF":
        send(robot, f"#{channels[status]}{on}\r")
    print("LED:", status)


def servo(robot, channel, position):
    if type(channel) is not int or not 0 <= channel <= 5:
        raise ValueError("Invalid servo channel.")

    minimum = 500 if channel == 5 else 600

    if type(position) is not int or not minimum <= position <= 2600:
        raise ValueError("Invalid servo position.")

    print(f"{JOINTS[channel]}: {position} us")
    send(robot, f"#{channel}P{position}T{MOVE_TIME}\r")

    if robot is not None:
        time.sleep(MOVE_TIME / 1000)


def valid_arm_pose(pose):
    return len(pose) == 5 and all(
        type(v) is int and 600 <= v <= 2600 for v in pose
    )


def move(robot, positions, reverse=False):
    if not valid_arm_pose(positions):
        raise ValueError("Invalid arm position.")

    channels = range(4, -1, -1) if reverse else range(5)

    for channel in channels:
        servo(robot, channel, positions[channel])
        if robot is not None:
            time.sleep(WAIT_TIME)


def open_gripper(robot):
    print("OPENING GRIPPER")
    servo(robot, 5, GRIP_OPEN)


def close_gripper(robot):
    print("CLOSING GRIPPER")
    servo(robot, 5, GRIP_CLOSED)


# ==================== KEY RETRIEVAL ====================

def check_action(key):
    if key not in KEYS:
        raise ValueError("Unsupported key.")

    if not all(valid_arm_pose(pose) for pose in KEYS[key]):
        raise ValueError(f"Key {key}: Invalid joint positions.")

    if not all(type(v) is int and 500 <= v <= 2600
               for v in (GRIP_OPEN, GRIP_CLOSED)):
        raise ValueError("Invalid gripper position.")


def pickup(robot, key):
    check_action(key)
    start, target, returned = KEYS[key]

    leds(robot, "RED")
    print("MOVING TO START")
    move(robot, start)

    leds(robot, "YELLOW")
    open_gripper(robot)

    print(f"APPROACHING KEY {key}")
    move(robot, target)
    close_gripper(robot)

    print("RETURNING WITH KEY")
    move(robot, returned, reverse=True)

    print("RELEASING KEY")
    open_gripper(robot)

    leds(robot, "GREEN")
    print(f"Key {key}: Sequence completed.")


# ==================== TEACH VALIDATION ====================

def valid_teach_pose(pose):
    return isinstance(pose, list) and len(pose) == 6 and all(
        type(v) is int and TEACH_LIMITS[i][0] <= v <= TEACH_LIMITS[i][1]
        for i, v in enumerate(pose)
    )


def valid_sequence(sequence):
    if not isinstance(sequence, list):
        return False

    if not 2 <= len(sequence) <= MAX_MOVEMENTS + 1:
        return False

    if not all(valid_teach_pose(pose) for pose in sequence):
        return False

    for previous, current in zip(sequence, sequence[1:]):
        changes = [
            abs(a - b) for a, b in zip(previous, current) if a != b
        ]
        if len(changes) != 1:
            return False

    return True


# ==================== SAVE AND LOAD ====================

def load_sequences():
    if not TEACH_FILE.exists():
        return {}

    data = json.loads(TEACH_FILE.read_text())

    if not isinstance(data, dict):
        raise ValueError("Invalid teaching file.")

    if not all(valid_sequence(seq) for seq in data.values()):
        raise ValueError("Invalid saved movements.")

    return data


def save_sequence(name, sequence):
    if not name or not valid_sequence(sequence):
        raise ValueError("Invalid name or sequence.")

    data = load_sequences()

    data[name] = sequence
    temporary = TEACH_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2))
    temporary.replace(TEACH_FILE)

    print(f"Saved sequence: {name}")
    return True


# ==================== GRAPHICAL TEACH MODE ====================

def teach_mode(robot):
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog

    if not DRY_RUN and not TEACH_HARDWARE_ENABLED:
        print('Hardware Teach Mode disabled.')
        return
    root = tk.Tk()
    root.title('AL5D Robot Arm - Teach Mode')
    root.geometry('760x720')
    root.minsize(680, 650)
    if not valid_teach_pose(HOME) or not messagebox.askyesno(
        'Starting Position', 'Confirm actual home pose: joints 0–4 at 1500 us, '
        'gripper at 500 us, and workspace clear. No movement is sent until '
        'you use the controls.', parent=root):
        root.destroy()
        return
    current = HOME.copy()
    history = [current.copy()]
    recorded = []
    pending = []
    controls, sliders = [], []
    busy = stopped = failed = False
    operation = ''
    checkpoints = 0
    status = tk.StringVar(value='READY')
    pose_count = tk.StringVar(value='Recorded positions: 0')
    gripper_text = tk.StringVar(value=f'Gripper: {current[5]} us')

    def update_controls():
        state = 'disabled' if busy or failed else 'normal'
        for widget in controls:
            widget.configure(state=state)
        for i, slider in enumerate(sliders):
            low, high = TEACH_LIMITS[i]
            slider.configure(state='disabled' if low == high else state)

    def update_sliders():
        for i, slider in enumerate(sliders):
            slider.configure(state='normal')
            slider.set(current[i])
        gripper_text.set(f'Gripper: {current[5]} us')
        update_controls()

    def hardware_error(error):
        nonlocal busy, failed
        busy, failed = False, True
        pending.clear()
        update_controls()
        status.set('HARDWARE ERROR')
        messagebox.showerror('Robot Error', f'{error}\nCheck robot before restarting.', parent=root)

    def finish():
        nonlocal busy, operation
        busy = False
        update_sliders()
        try:
            status.set('STOPPED' if stopped else 'READY')
            leds(robot, 'RED' if stopped else 'GREEN')
        except Exception as error:
            hardware_error(error)
        operation = ''

    def next_move():
        if stopped or not pending:
            finish()
            return
        target = pending.pop(0)
        changed = [i for i in range(6) if current[i] != target[i]]
        if not valid_teach_pose(target) or len(changed) != 1:
            hardware_error('Invalid movement transition.')
            return
        channel = changed[0]
        try:
            position = target[channel]
            print(f'{JOINTS[channel]}: {position} us')
            send(robot, f'#{channel}P{position}T{MOVE_TIME}\r')
            current[:] = target
            if operation == 'HOME':
                history.pop()
            else:
                history.append(current.copy())
            update_sliders()
            root.after(MOVE_TIME + int(WAIT_TIME * 1000) if robot is not None else 10, next_move)
        except Exception as error:
            hardware_error(error)

    def start_movement(sequence, label):
        nonlocal busy, stopped, operation
        if busy or failed or not sequence:
            return
        if not valid_sequence([current.copy()] + sequence):
            messagebox.showerror('Error', 'Invalid movement sequence.', parent=root)
            update_sliders()
            return
        if label != 'HOME' and len(history) + len(sequence) > MAX_MOVEMENTS + 1:
            messagebox.showwarning('Movement limit', 'Return home before continuing.', parent=root)
            update_sliders()
            return
        busy, stopped, operation = True, False, label
        pending[:] = [pose.copy() for pose in sequence]
        update_controls()
        status.set(label)
        try:
            leds(robot, 'RED' if label == 'HOME' else 'YELLOW')
            root.after(10, next_move)
        except Exception as error:
            hardware_error(error)

    def manual_move(channel, value):
        if busy or failed:
            return
        position = int(float(value))
        if position == current[channel]:
            return
        target = current.copy()
        target[channel] = position
        start_movement([target], 'MANUAL MOVEMENT')

    def record_position():
        nonlocal recorded, checkpoints
        if busy or failed:
            return
        if len(history) < 2 or recorded == history:
            messagebox.showinfo('Record', 'Move a joint before recording.', parent=root)
            return
        recorded = [pose.copy() for pose in history]
        checkpoints += 1
        pose_count.set(f'Recorded positions: {checkpoints}')
        status.set('POSITION RECORDED')

    def save_recording():
        if busy or failed:
            return
        if not valid_sequence(recorded):
            messagebox.showwarning('Save', 'Record a movement first.', parent=root)
            return
        name = simpledialog.askstring('Save Sequence', 'Enter sequence name:', parent=root)
        if not name or not name.strip():
            return
        name = name.strip()
        try:
            if name in load_sequences() and not messagebox.askyesno('Overwrite', f'Replace {name}?', parent=root):
                return
            save_sequence(name, recorded)
            status.set(f'SAVED: {name}')
            messagebox.showinfo('Saved', f'Sequence {name} saved.', parent=root)
        except (ValueError, OSError) as error:
            messagebox.showerror('Save Error', str(error), parent=root)

    def replay_recording():
        if busy or failed:
            return
        try:
            data = load_sequences()
        except (ValueError, OSError) as error:
            messagebox.showerror('Load Error', str(error), parent=root)
            return
        if not data:
            messagebox.showinfo('Replay', 'No saved sequences.', parent=root)
            return
        name = simpledialog.askstring('Replay Sequence', 'Available sequences:\n' + '\n'.join(data) + '\nEnter name:', parent=root)
        if not name:
            return
        if name not in data:
            messagebox.showerror('Replay', 'Sequence not found.', parent=root)
            return
        sequence = data[name]
        if current != sequence[0]:
            messagebox.showwarning('Starting Position', 'Return to the recorded starting pose first.', parent=root)
            return
        if messagebox.askyesno('Replay', 'Confirm clear workspace and safe path.', parent=root):
            start_movement(sequence[1:], 'REPLAYING')

    def home_position():
        if busy or failed:
            return
        if len(history) == 1:
            status.set('ALREADY HOME')
            return
        if messagebox.askyesno('Return Home', 'Retrace the movement path? Confirm workspace is clear.', parent=root):
            start_movement([p.copy() for p in reversed(history[:-1])], 'HOME')

    def clear_recording():
        nonlocal recorded, checkpoints
        if not busy and not failed and messagebox.askyesno('Clear', 'Discard current recording?', parent=root):
            recorded, checkpoints = [], 0
            pose_count.set('Recorded positions: 0')
            status.set('RECORDING CLEARED')

    def stop_movement():
        nonlocal stopped
        if busy:
            stopped = True
            pending.clear()
            status.set('STOPPING AFTER CURRENT MOVE')

    def close_window():
        if busy:
            stop_movement()
            messagebox.showinfo('Stopping', 'Wait for the current movement to finish before closing.', parent=root)
        else:
            root.destroy()

    frame = ttk.Frame(root, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='AL5D ROBOT ARM', font=('Helvetica', 24, 'bold')).pack(pady=5)
    ttk.Label(frame, text='Manual Control and Teach Mode', font=('Helvetica', 14)).pack(pady=(0, 15))
    joints = ttk.LabelFrame(frame, text='Joint Position Control', padding=10)
    joints.pack(fill='x', pady=5)
    for channel in range(5):
        low, high = TEACH_LIMITS[channel]
        slider = tk.Scale(joints, label=JOINTS[channel], from_=low, to=high,
                          orient='horizontal', resolution=1, length=500, font=('Helvetica', 11))
        slider.set(current[channel])
        slider.pack(fill='x')
        slider.bind('<ButtonRelease-1>', lambda event, ch=channel, s=slider: manual_move(ch, s.get()))
        slider.bind('<KeyRelease>', lambda event, ch=channel, s=slider: manual_move(ch, s.get()))
        sliders.append(slider)
    grip = ttk.LabelFrame(frame, text='Gripper Control', padding=10)
    grip.pack(fill='x', pady=10)
    ttk.Label(grip, textvariable=gripper_text).pack()
    row = ttk.Frame(grip)
    row.pack(fill='x')
    for label, position in [('OPEN GRIPPER', GRIP_OPEN), ('CLOSE GRIPPER', GRIP_CLOSED)]:
        button = ttk.Button(row, text=label, command=lambda p=position: manual_move(5, p))
        button.pack(side='left', fill='x', expand=True, padx=5)
        controls.append(button)
    teach = ttk.LabelFrame(frame, text='Sequence Control', padding=10)
    teach.pack(fill='x')
    buttons = [('Home Position', home_position), ('Record Position', record_position),
               ('Save Sequence', save_recording), ('Replay Sequence', replay_recording),
               ('Clear Recording', clear_recording)]
    for i, (label, callback) in enumerate(buttons):
        button = ttk.Button(teach, text=label, command=callback)
        button.grid(row=i//2, column=i%2, sticky='ew', padx=5, pady=5)
        controls.append(button)
    for i in range(2):
        teach.columnconfigure(i, weight=1)
    ttk.Button(teach, text='STOP SEQUENCE', command=stop_movement).grid(row=2, column=1, sticky='ew', padx=5, pady=5)
    ttk.Label(frame, textvariable=pose_count).pack(pady=5)
    ttk.Label(frame, textvariable=status, font=('Helvetica', 14, 'bold')).pack(pady=5)
    root.protocol('WM_DELETE_WINDOW', close_window)
    update_controls()
    leds(robot, 'GREEN')
    root.mainloop()


# ==================== MAIN PROGRAM ====================

def main():
    print("\nAL5D AI ROBOT ARM")
    print("1 - Keyboard")
    print("2 - Microphone")
    print("3 - Teach Mode")

    mode = input("Choose: ").strip()

    if mode not in {"1", "2", "3"}:
        return

    client = connect_ai() if mode == "2" else None
    robot = None

    try:
        if not DRY_RUN:
            import serial
            robot = serial.Serial(PORT, BAUD, timeout=1, write_timeout=2)
            time.sleep(1)
        else:
            print("SIMULATION MODE")

        leds(robot, "GREEN")

        if mode == "3":
            teach_mode(robot)
            return

        while True:
            if mode == "1":
                message = input(
                    "\nA - Key A | B - Key B | C - Key C"
                    "\nQ - Quit\nEnter command: "
                ).strip()
            else:
                try:
                    message = listen(client)
                except Exception as error:
                    print("Microphone error:", type(error).__name__)
                    continue

            if not message:
                continue

            if message.lower().rstrip(".!?") in {
                "q", "quit", "exit", "stop program"
            }:
                break

            if mode == "1" and message.upper() in KEYS:
                action = message.upper()
            else:
                try:
                    if client is None:
                        client = connect_ai()
                    action = ask_ai(client, message)
                except Exception as error:
                    print("AI error:", type(error).__name__)
                    continue

            print("AI DECISION:", action)

            if action in KEYS:
                check_action(action)
                speak(f"Retrieving Key {action}.")
                pickup(robot, action)

                status = "simulated" if DRY_RUN else "completed"
                speak(f"Key {action} retrieval {status}.")

            elif action == "CHAT":
                try:
                    chat(client, message)
                except Exception as error:
                    print("Chat error:", type(error).__name__)

            else:
                speak("Please specify Key A, B or C.")

    finally:
        if robot is not None:
            try:
                leds(robot, "OFF")
            except Exception:
                pass
            finally:
                robot.close()

        print("PROGRAM CLOSED")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Program interrupted. Check robot position.")
    except Exception as error:
        print("ERROR:", type(error).__name__, error)
        print("Check robot before restarting.")
