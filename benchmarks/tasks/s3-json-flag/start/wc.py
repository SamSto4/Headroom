import sys


def count(text):
    return {"lines": len(text.splitlines()), "words": len(text.split())}


def main(argv):
    with open(argv[0], encoding="utf-8") as fh:
        result = count(fh.read())
    print(result["lines"], result["words"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
