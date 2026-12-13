from app.services.export import build_srt, build_txt, build_vtt, cues


def w(t, s, e, sp=None, deleted=False):
    return {"text": t, "type": "word", "start_ms": s, "end_ms": e, "speaker": sp, "is_deleted": deleted}


def test_txt_hides_deleted_and_groups_speakers():
    words = [w("გამარჯობა", 0, 500, "Nino"), w("x", 500, 600, "Nino", True), w("როგორ", 600, 900, "Nino"),
             w("კარგად", 3000, 3500, "Giorgi")]
    txt = build_txt(words)
    assert "Nino: გამარჯობა როგორ" in txt and "Giorgi: კარგად" in txt and " x " not in txt


def test_cues_respect_limits():
    words = [w("სიტყვა", i * 400, i * 400 + 350) for i in range(30)]
    cs = cues(words)
    assert all(len(t) <= 42 for _, _, t in cs)
    assert all(e - s <= 6000 for s, e, _ in cs)
    assert all(cs[i][1] <= cs[i + 1][0] for i in range(len(cs) - 1))


def test_srt_vtt_format():
    words = [w("ერთი", 1000, 1500), w("ორი", 1500, 2000)]
    srt = build_srt(words)
    assert srt.startswith("1\r\n00:00:01,000 --> 00:00:02,000\r\nერთი ორი")
    assert build_vtt(words).startswith("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nერთი ორი")
