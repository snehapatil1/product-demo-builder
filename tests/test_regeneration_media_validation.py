"""Regeneration must reject invalid video and screenshots before publication."""
import shutil
import subprocess
import pytest
from PIL import Image
from core import history


def test_invalid_recording_rejected(tmp_path):
    (tmp_path / 'recording').mkdir(); (tmp_path / 'screens').mkdir()
    (tmp_path / 'recording/video.webm').write_bytes(b'not video')
    Image.new('RGB', (8, 8)).save(tmp_path / 'screens/step_01.png')
    with pytest.raises(ValueError, match='recording'):
        history._validate_staged_media(tmp_path, [{'step_id': 1, 'screenshot': 'screens/step_01.png'}])


def test_valid_recording_but_invalid_screenshot_rejected(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required')
    (tmp_path / 'recording').mkdir(); (tmp_path / 'screens').mkdir()
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=64x64:r=10:d=1', '-c:v', 'libvpx-vp9', '-y', str(tmp_path / 'recording/video.webm')], check=True)
    (tmp_path / 'screens/step_01.png').write_bytes(b'not image')
    with pytest.raises(ValueError, match='screenshot'):
        history._validate_staged_media(tmp_path, [{'step_id': 1, 'screenshot': 'screens/step_01.png'}])


def test_valid_recording_and_screenshot_accepted(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required')
    (tmp_path / 'recording').mkdir(); (tmp_path / 'screens').mkdir()
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=64x64:r=10:d=1', '-c:v', 'libvpx-vp9', '-y', str(tmp_path / 'recording/video.webm')], check=True)
    Image.new('RGB', (8, 8)).save(tmp_path / 'screens/step_01.png')
    history._validate_staged_media(tmp_path, [{'step_id': 1, 'screenshot': 'screens/step_01.png'}])
