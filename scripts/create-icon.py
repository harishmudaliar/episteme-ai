"""Generate the simple branded Windows ICO using only Python's standard library."""
import struct
from pathlib import Path

size = 256
pixels = bytearray()
for y in range(size):
    for x in range(size):
        inside = 32 <= x < 224 and 32 <= y < 224
        color = (79, 70, 229, 255) if inside else (0, 0, 0, 0)
        # White E monogram, rendered as three bars and a vertical stroke.
        if inside and ((60 <= x < 92 and 68 <= y < 188) or (92 <= x < 196 and (68 <= y < 96 or 108 <= y < 136 or 160 <= y < 188))):
            color = (255, 255, 255, 255)
        b, g, r, a = color
        pixels.extend((b, g, r, a))
# DIB pixel rows are bottom-up; append a transparent AND mask (padded to 4-byte rows).
pixels = b''.join(pixels[y * size * 4:(y + 1) * size * 4] for y in reversed(range(size)))
mask = bytes(((size + 31) // 32) * 4 * size)
dib = struct.pack('<IIIHHIIIIII', 40, size, size * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0) + pixels + mask
dimension = 0 if size == 256 else size
header = struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', dimension, dimension, 0, 0, 1, 32, len(dib), 22)
Path('electron/assets/episteme.ico').write_bytes(header + dib)
