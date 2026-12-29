"""合成記録を使い、両比較器の終了コードと保存結果を確認する。"""
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent


def write_frames(directory, rows):
    (directory / "frames.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


class Compare(unittest.TestCase):
    def setUp(self):
        build = TOOLS.parent / "build"
        build.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=build)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ref = self.root / "reference"
        self.target = self.root / "target"
        self.ref.mkdir()
        self.target.mkdir()
        self.out = self.root / "out"

    def run_cli(self, status, mode="frame", frames=1):
        result = subprocess.run(
            [sys.executable, "-I", TOOLS / f"{mode}_compare.py",
             "--reference", self.ref, "--target", self.target,
             "--width", "3", "--height", "2", "--frames", str(frames),
             "--interval", "2", "--out", self.out],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def summary(self):
        return json.loads((self.out / "summary.json").read_text(encoding="utf-8"))

    def test_interval_boundary(self):
        rows = [dict(frame=i, state=[i], audio=None) for i in range(1, 6)]
        write_frames(self.ref, rows)
        rows[1]["state"] = [20]
        rows[2].update(state=[30], audio=[1])
        write_frames(self.target, rows)
        self.run_cli(1, frames=5)
        summary = self.summary()
        self.assertEqual([(b["start"], b["end"], b["different"])
                          for b in summary["intervals"]], [(1, 2, 1), (3, 4, 1), (5, 5, 0)])
        total = summary["overall"]
        self.assertEqual(total["matched"], 3)
        self.assertEqual(total["first_difference"]["frame"], 2)
        self.assertEqual(total["max_difference"]["frame"], 3)
        self.assertEqual(total["fields"]["state"]["different"], 2)
        self.assertEqual(total["fields"]["audio"]["matched"], 4)
        lines = (self.out / "details.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["frame"] for line in lines], [1, 2, 3, 4, 5])

    def test_scroll(self):
        write_frames(self.ref, [dict(frame=1, scroll={"x": 255}, state=0)])
        write_frames(self.target, [dict(frame=1, scroll={"x": 255}, state=1)])
        self.run_cli(0, "scroll")
        fields = self.summary()["overall"]["fields"]
        self.assertEqual(set(fields), {"x"})
        self.assertEqual(fields["x"]["matched"], 1)
        write_frames(self.target, [dict(frame=1, scroll={"x": 0}, state=0)])
        self.out = self.root / "changed"
        self.run_cli(1, "scroll")
        self.assertEqual(self.summary()["overall"]["fields"]["x"]["different"], 1)

    def test_rgb(self):
        (self.ref / "screen.rgb").write_bytes(bytes(36))
        pixels = bytearray(36)
        pixels[15:18] = bytes([1, 2, 3])
        pixels[18] = pixels[35] = 255
        (self.target / "screen.rgb").write_bytes(pixels)
        self.run_cli(1, frames=2)
        rgb = self.summary()["overall"]["rgb"]
        first = rgb["first_difference"]
        self.assertEqual((first["frame"], first["pixels"], first["bbox"]), (1, 1, [2, 1, 2, 1]))
        self.assertEqual(first["target"], [1, 2, 3])
        largest = rgb["max_difference"]
        self.assertEqual((largest["frame"], largest["pixels"], largest["bbox"]), (2, 2, [0, 0, 2, 1]))

    def test_missing_frames_and_fields(self):
        rows = [dict(frame=i, state=i, input=0) for i in (1, 3, 4)]
        write_frames(self.ref, rows)
        rows[0]["state"] = 9
        rows[2].pop("state")
        write_frames(self.target, rows)
        self.run_cli(2, frames=4)
        state = self.summary()["overall"]["fields"]["state"]
        self.assertEqual((state["matched"], state["different"], state["missing"]), (1, 1, 2))

    def test_rgb_incomplete(self):
        (self.ref / "screen.rgb").write_bytes(bytes(18))
        (self.target / "screen.rgb").write_bytes(bytes(17))
        self.run_cli(2)

    def test_missing_rgb(self):
        for directory in (self.ref, self.target):
            write_frames(directory, [dict(frame=1, state=0)])
        (self.ref / "screen.rgb").write_bytes(bytes(18))
        self.run_cli(2)
        total = self.summary()["overall"]
        self.assertEqual(total["rgb"]["missing"], 1)
        self.assertEqual(total["fields"]["state"]["matched"], 1)
        self.assertEqual(total["matched"], 0)

    def test_scroll_rgb(self):
        for directory in (self.ref, self.target):
            write_frames(directory, [dict(frame=1, scroll={"x": 0})])
        (self.ref / "screen.rgb").write_bytes(bytes(18))
        (self.target / "screen.rgb").write_bytes(bytes(17) + b"\x01")
        self.run_cli(1, "scroll")
        total = self.summary()["overall"]
        self.assertEqual(total["rgb"]["different"], 1)
        self.assertEqual(total["fields"]["x"]["matched"], 1)

    def test_scroll_required(self):
        for directory in (self.ref, self.target):
            (directory / "screen.rgb").write_bytes(bytes(18))
        self.run_cli(2, "scroll")

    def test_invalid_frame_numbers(self):
        for i, numbers in enumerate(([1, 1], [2, 1], [0, 1], [True, 2])):
            with self.subTest(numbers=numbers):
                self.out = self.root / str(i)
                for directory in (self.ref, self.target):
                    write_frames(directory, [dict(frame=n, state=0) for n in numbers])
                self.run_cli(2, frames=2)

    def test_decimal_differences(self):
        for directory, values in [(self.ref, ('1.0000000000000001', '1e308')),
                                  (self.target, ('1.0', '-1e308'))]:
            (directory / 'frames.jsonl').write_text(
                ''.join(f'{{"frame":{i},"state":{value}}}\n'
                        for i, value in enumerate(values, 1)), encoding='utf-8')
        self.run_cli(1, frames=2)
        state = self.summary()['overall']['fields']['state']
        self.assertEqual(state['different'], 2)
        self.assertEqual(Decimal(state['first_difference']['delta']), Decimal('1e-16'))
        self.assertEqual(Decimal(state['max_difference']['delta']), Decimal('2e308'))
        rows = (self.out / 'details.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual([Decimal(json.loads(r)['fields']['state']['reference']) for r in rows],
                         [Decimal('1.0000000000000001'), Decimal('1e308')])

    def test_existing_output(self):
        for directory in (self.ref, self.target):
            write_frames(directory, [dict(frame=1, state=0)])
        self.run_cli(0)
        before = self.summary()
        self.run_cli(2)
        self.assertEqual(self.summary(), before)


if __name__ == "__main__":
    unittest.main()
