"""Offline verification: serial protocol, retrieval, AI routing and persistence.
No hardware, API credentials, microphone or GUI display are required.
"""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

SOURCE = Path(os.environ.get('AL5D_SOURCE', Path(__file__).resolve().parents[1] / 'GDIP_CODE.py'))
spec = importlib.util.spec_from_file_location('al5d_controller', SOURCE)
arm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arm)


class SerialRecorder:
    def __init__(self):
        self.commands = []
        self.flushes = 0

    def write(self, data):
        self.commands.append(data.decode('ascii'))
        return len(data)

    def flush(self):
        self.flushes += 1


@pytest.fixture
def robot(monkeypatch):
    monkeypatch.setattr(arm, 'DRY_RUN', False)
    monkeypatch.setattr(arm.time, 'sleep', lambda _: None)
    return SerialRecorder()


def test_send_serial(robot):
    arm.send(robot, '#0P1500T1000\r')
    assert robot.commands == ['#0P1500T1000\r']
    assert robot.flushes == 1


def test_short_serial_write():
    device = Mock()
    device.write.return_value = 0
    with pytest.raises(OSError):
        arm.send(device, '#0P1500T1000\r')


def test_missing_connection(monkeypatch):
    monkeypatch.setattr(arm, 'DRY_RUN', False)
    with pytest.raises(RuntimeError):
        arm.send(None, '#0P1500T1000\r')


@pytest.mark.parametrize('channel', range(6))
def test_servo_command(robot, channel):
    arm.servo(robot, channel, 1500)
    assert robot.commands == [f'#{channel}P1500T{arm.MOVE_TIME}\r']


@pytest.mark.parametrize('channel,position', [(-1,1500),(6,1500),(True,1500),(0,599),(0,2601),(5,499),(5,2601),(0,1500.0),(0,True)])
def test_invalid_servo(robot, channel, position):
    with pytest.raises(ValueError):
        arm.servo(robot, channel, position)
    assert not robot.commands


@pytest.mark.parametrize('status', ['RED','YELLOW','GREEN','OFF'])
def test_led_protocol(robot, status):
    channels = {'RED':arm.RED_LED,'YELLOW':arm.YELLOW_LED,'GREEN':arm.GREEN_LED}
    off, on = ('L','H') if arm.LED_ACTIVE_HIGH else ('H','L')
    assert len(set(channels.values())) == 3
    arm.leds(robot, status)
    assert set(robot.commands[:3]) == {f'#{c}{off}\r' for c in channels.values()}
    assert robot.commands[3:] == ([] if status == 'OFF' else [f'#{channels[status]}{on}\r'])


@pytest.mark.parametrize('key', ['A','B','C'])
def test_retrieval_order(robot, key):
    arm.pickup(robot, key)
    start, target, returned = arm.KEYS[key]
    def cmd(ch, p):
        return f'#{ch}P{p}T{arm.MOVE_TIME}\r'
    expected = [cmd(i,p) for i,p in enumerate(start)]
    expected += [cmd(5,arm.GRIP_OPEN)]
    expected += [cmd(i,p) for i,p in enumerate(target)]
    expected += [cmd(5,arm.GRIP_CLOSED)]
    expected += [cmd(i,returned[i]) for i in reversed(range(5))]
    expected += [cmd(5,arm.GRIP_OPEN)]
    moves = [c for c in robot.commands if 'P' in c]
    assert moves == expected
    on = 'H' if arm.LED_ACTIVE_HIGH else 'L'
    red, yellow, green = [f'#{c}{on}\r' for c in (arm.RED_LED,arm.YELLOW_LED,arm.GREEN_LED)]
    assert robot.commands.index(red) < robot.commands.index(expected[0])
    assert robot.commands.index(yellow) < robot.commands.index(cmd(5,arm.GRIP_OPEN))
    assert robot.commands[-1] == green
    assert robot.commands[-5] == cmd(5,arm.GRIP_OPEN)


def test_unsupported_key(robot):
    with pytest.raises(ValueError):
        arm.pickup(robot, 'D')
    assert not robot.commands


@pytest.mark.parametrize('pose', [[],[1500]*4,[1500]*6,[599]*5,[2601]*5,[1500.0]*5])
def test_invalid_arm_pose(pose):
    assert not arm.valid_arm_pose(pose)


@pytest.mark.parametrize('text,expected', [('Get Key A',{'A'}),('second key',{'B'}),('third key',{'C'}),('key a and key b',{'A','B'}),('hello',set())])
def test_key_parser(text, expected):
    assert arm.named_keys(text) == expected


def fake_client(answer):
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(output_text=answer)
    return client


@pytest.mark.parametrize('text,answer,expected', [('Get Key A','A','A'),('Get Key B','B','B'),('Get Key C','C','C'),('Get Key A','B','INVALID'),('hello','CHAT','CHAT'),('Get Key A','unexpected','INVALID'),('If I wanted Key A','A','INVALID')])
def test_ai_routing(text, answer, expected):
    assert arm.ask_ai(fake_client(answer), text) == expected


@pytest.mark.parametrize('text', ['','Do not get Key A','Get key A and key B','Get all keys','Get key D','Stop'])
def test_reject_before_api(text):
    client = fake_client('A')
    assert arm.ask_ai(client, text) == 'INVALID'
    client.responses.create.assert_not_called()


def sample_sequence():
    home = [arm.TEACH_LIMITS[i][0] for i in range(6)]
    target = home.copy()
    ch = next(i for i in range(6) if arm.TEACH_LIMITS[i][1] > home[i])
    target[ch] += 1
    return [home,target]


def test_teach_pose_and_sequence():
    seq = sample_sequence()
    assert arm.valid_teach_pose(seq[0])
    assert arm.valid_sequence(seq)


@pytest.mark.parametrize('kind',['empty','single','duplicate','out_of_range','two_joints','wrong_type'])
def test_invalid_teach_sequence(kind):
    seq = sample_sequence()
    if kind == 'empty': seq = []
    elif kind == 'single': seq = seq[:1]
    elif kind == 'duplicate': seq[1] = seq[0].copy()
    elif kind == 'out_of_range': seq[1][0] = arm.TEACH_LIMITS[0][1] + 1
    elif kind == 'two_joints':
        seq[1][5] = arm.TEACH_LIMITS[5][1]
        if seq[0][5] == seq[1][5]: pytest.skip('Gripper range fixed')
    elif kind == 'wrong_type': seq[1][0] = float(seq[1][0])
    assert not arm.valid_sequence(seq)


def test_save_load_roundtrip(tmp_path, monkeypatch):
    path = tmp_path / 'taught_positions.json'
    monkeypatch.setattr(arm, 'TEACH_FILE', path)
    assert arm.load_sequences() == {}
    seq = sample_sequence()
    arm.save_sequence('demo', seq)
    assert arm.load_sequences() == {'demo':seq}
    assert not path.with_suffix('.tmp').exists()


def test_bad_saved_data(tmp_path, monkeypatch):
    path = tmp_path / 'taught_positions.json'
    path.write_text('{"broken": []}')
    monkeypatch.setattr(arm, 'TEACH_FILE', path)
    with pytest.raises(ValueError):
        arm.load_sequences()


def test_save_invalid_sequence(tmp_path, monkeypatch):
    path = tmp_path / 'taught_positions.json'
    monkeypatch.setattr(arm, 'TEACH_FILE', path)
    with pytest.raises(ValueError):
        arm.save_sequence('bad', [])
    assert not path.exists()
