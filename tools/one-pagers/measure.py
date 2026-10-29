# Prints the ink bands of a built one-pager and the gap above each, in CSS px, so spacing is
# checked on the letters, not the CSS boxes (the nairon-statics rule).
#   python3 -I tools/one-pagers/measure.py out/podcast-guest-d.pdf [x0 x1]
# Light ink on the dark stage and dark ink on the paper both count; x0..x1 (CSS px, default 56..560)
# keeps the planet out of the scan. Needs sips (macOS) and ffmpeg.
import os, subprocess, sys, tempfile
W, H = 794 * 2, 1123 * 2
x0, x1 = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (56, 560)
png = os.path.join(tempfile.mkdtemp(), 'page.png')
subprocess.run(['sips', '-s', 'format', 'png', '-z', str(H), str(W), sys.argv[1], '--out', png], capture_output=True, check=True)
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', png, '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
def ink(y):
    row = raw[y * W + x0 * 2: y * W + x1 * 2]
    bg = sorted(row)[len(row) // 2]                      # the row's background: dark stage or light paper
    return any(abs(p - bg) > 90 for p in row)
bands, start = [], None
for y in range(H):
    if ink(y) and start is None: start = y
    if not ink(y) and start is not None: bands.append((start, y - 1)); start = None
if start is not None: bands.append((start, H - 1))
prev = None
for a, b in bands:
    print(f"{a / 2:7.1f}-{b / 2:7.1f}  h={(b - a + 1) / 2:5.1f}  gap_above={(a - prev - 1) / 2 if prev is not None else a / 2:6.1f}")
    prev = b
