def chunk(seq, size):
    return [list(seq[i:i + size]) for i in range(0, len(seq), size)]
