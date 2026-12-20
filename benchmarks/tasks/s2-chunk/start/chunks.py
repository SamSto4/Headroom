def chunk(seq, size):
    """Split seq into lists of length size."""
    return [list(seq[i:i + size]) for i in range(0, len(seq) - size + 1, size)]
