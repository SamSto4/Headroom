def merge_intervals(intervals):
    ordered = sorted(intervals)
    for start, end in ordered:
        if start > end:
            raise ValueError("start after end")
    merged = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
