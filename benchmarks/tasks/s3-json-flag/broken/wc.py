import sys


def count(text):
    return {"lines": len(text.splitlines()), "words": len(text.split())}


def main(argv):
    as_json = "--json" in argv
    paths = [a for a in argv if a != "--json"]
    with open(paths[0], encoding="utf-8") as fh:
        result = count(fh.read())
    print(result if as_json else f"{result['lines']} {result['words']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
