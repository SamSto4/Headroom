

def test_the_hint_reads_as_a_sentence():
    from headroom.router import engine, hook
    s = engine.decide("Rename the variable tmp to total in utils.py")
    line = hook.hint_line(s)
    assert line.startswith("Headroom's model router gives a ")
