from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from subtitle_file import read_srt


def test_read_srt_arabic_frame_times(tmp_path):
    path = tmp_path / "arabic.srt"
    path.write_text("1\n00:00:00,083 --> 00:00:01,208\nكيف تبدو شبكة\n\n"
                    "2\n00:00:01,208 --> 00:00:03,000\nالقطارات في الخليج؟\n", encoding="utf-8")
    assert read_srt(path) == [
        {"start": 2, "end": 29, "text": "كيف تبدو شبكة"},
        {"start": 29, "end": 72, "text": "القطارات في الخليج؟"},
    ]


def test_read_srt_rejects_overlap(tmp_path):
    path = tmp_path / "bad.srt"
    path.write_text("1\n00:00:00,000 --> 00:00:01,000\nأول\n\n"
                    "2\n00:00:00,500 --> 00:00:02,000\nثان\n", encoding="utf-8")
    with pytest.raises(ValueError, match="overlapping"):
        read_srt(path)
