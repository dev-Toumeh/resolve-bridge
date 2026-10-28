import pytest

from kit.captions import (Caption, Word, build_captions, fix_text, source_frames,
                          srt_text, srt_time, timeline_words)


def test_timecode_mapping_and_trim():
    tr = {"segments": [{"words": [
        {"start": "00:00:07:02", "end": "00:00:07:14", "text": " 900"},
        {"start": "00:00:15:00", "end": "00:00:15:10", "text": "خارج"}]}]}
    assert source_frames("01:00:00:00") == 86400
    assert timeline_words(tr, 88059, 0, 88397, 86400) == [Word(1829, 1841, "900")]
    assert timeline_words(tr, 88059, 170, 88071, 86400) == [Word(1659, 1671, "900")]
    with pytest.raises(ValueError):
        source_frames("00:00:00:24")


def test_fix_list_whole_words_and_punctuation():
    assert fix_text("  من القويفات،   إلى دبي ") == "من الغويفات، إلى دبي"
    assert fix_text("بالقويفات") == "بالقويفات"
    assert fix_text("خط", {"خط": "سكة"}) == "سكة"


def test_splitting_preserves_words_limits_and_timing():
    words = [Word(i * 12, i * 12 + 10, w) for i, w in enumerate(
        "أما في الإمارات العربية المتحدة فقد تم إنجاز شبكة قطارات الاتحاد التي تمتد على مسافة 900 كم".split())]
    captions = build_captions(words)
    assert " ".join(c.text for c in captions) == " ".join(w.text for w in words)
    assert all(len(c.text) <= 25 and "\n" not in c.text for c in captions)
    assert all(c.end - c.start >= 24 for c in captions)
    assert all(a.end == b.start for a, b in zip(captions, captions[1:]))
    assert captions[-1].end == words[-1].end + 12


@pytest.mark.parametrize("punctuation,gap", [(".", 0), ("؟", 0), ("", 11)])
def test_prefers_sentence_or_pause(punctuation, gap):
    words = [Word(0, 24, "مرحبا" + punctuation), Word(24 + gap, 60, "بالعالم"), Word(60, 84, "اليوم")]
    assert build_captions(words)[0].text == "مرحبا" + punctuation


def test_impossible_word_length_is_explicit():
    with pytest.raises(ValueError):
        build_captions([Word(0, 24, "x" * 26)])
    assert build_captions([]) == []
    assert build_captions([Word(0, 2, "نعم")]) == [Caption(0, 24, "نعم")]


def test_srt_exact_unicode_and_rounding():
    assert srt_time(1) == "00:00:00,042"
    assert srt_time(86400) == "01:00:00,000"
    assert srt_text([Caption(0, 25, "الغويفات")]) == "1\n00:00:00,000 --> 00:00:01,042\nالغويفات\n\n"
