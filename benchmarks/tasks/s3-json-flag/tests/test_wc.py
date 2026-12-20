import contextlib, io, json, os, tempfile, unittest
from wc import main


def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


class T(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("one two\nthree\n")

    def tearDown(self):
        os.remove(self.path)

    def test_plain_unchanged(self):
        self.assertEqual(run([self.path]), (0, "2 3\n"))

    def test_json_after_path(self):
        code, out = run([self.path, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"lines": 2, "words": 3})

    def test_json_before_path(self):
        code, out = run(["--json", self.path])
        self.assertEqual(json.loads(out), {"lines": 2, "words": 3})
