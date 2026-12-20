def compare_versions(a, b):
    pa, pb = a.split("+")[0].split("-")[0], b.split("+")[0].split("-")[0]
    return (pa > pb) - (pa < pb)
