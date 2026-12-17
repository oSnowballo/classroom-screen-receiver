"""生成完全合成、可复现的离线回放数据（不含任何真实课堂画面）。

用法：python tools/make_demo.py
输出：demo.bin、docs/demo.png

线格式来自课堂网络中的公开广播观察：每条记录是 LE32 毫秒时间戳、LE16
负载长度，随后是 UDP 负载。这里只生成自己绘制的占位画面，不抓取也不
复制任何真实屏幕内容。
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080
STEPS = 14


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)


BODY = lambda size: font("segoeui.ttf", size)
BOLD = lambda size: font("segoeuib.ttf", size)
MONO = lambda size: font("consola.ttf", size)
CN = lambda size: font("msyh.ttc", size)


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def blend(a: str, b: str, t: float) -> tuple[int, int, int]:
    x, y = hex_rgb(a), hex_rgb(b)
    return tuple(round(x[i] + (y[i] - x[i]) * t) for i in range(3))


def render(step: int) -> Image.Image:
    img = Image.new("RGB", (W, H), "#0b1220")
    d = ImageDraw.Draw(img)

    # 顶边的合成品牌色条。
    for i in range(24):
        d.rectangle((i * 80, 0, i * 80 + 79, 12), fill=blend("#22d3ee", "#8b5cf6", i / 23))

    d.text((84, 58), "课堂画面接收器", font=CN(76), fill="#f8fafc")
    d.text((90, 166), "SYNTHETIC DEMO  /  UDP 1989  /  RGB555  /  zlib", font=BOLD(29), fill="#38bdf8")

    done = step >= STEPS - 1
    badge_fill = "#064e3b" if done else "#172554"
    badge_line = "#34d399" if done else "#3b82f6"
    badge_text = "●  解码完成" if done else "◌  正在回放合成数据"
    d.rounded_rectangle((1364, 84, 1846, 148), radius=32, fill=badge_fill, outline=badge_line, width=2)
    d.text((1402, 96), badge_text, font=CN(31), fill="#a7f3d0" if done else "#bfdbfe")

    # 左侧：三个会依次出现的勾选步骤。
    d.rounded_rectangle((82, 260, 878, 900), radius=28, fill="#111c32", outline="#243653", width=3)
    d.text((122, 292), "接收管线", font=CN(40), fill="#e2e8f0")
    items = [
        ("01", "接收局域网广播分片"),
        ("02", "按编号拼回完整补丁"),
        ("03", "zlib 解压并绘制 RGB555"),
    ]
    for i, (n, text) in enumerate(items):
        y = 392 + i * 154
        checked = step >= i + 1
        box = "#10b981" if checked else "#334155"
        d.rounded_rectangle((124, y, 190, y + 66), radius=16, fill=box)
        if checked:
            d.line([(143, y + 34), (157, y + 48), (175, y + 21)], fill="#ecfdf5", width=7, joint="curve")
        else:
            d.text((139, y + 6), n, font=BOLD(30), fill="#94a3b8")
        d.text((222, y + 5), text, font=CN(38), fill="#f1f5f9" if checked else "#64748b")

    # 右侧：代码面板，后续逐步高亮三行代码。
    d.rounded_rectangle((914, 260, 1838, 900), radius=28, fill="#0c162c", outline="#243653", width=3)
    for i, color in enumerate(("#fb7185", "#fbbf24", "#34d399")):
        d.ellipse((950 + 32 * i, 290, 974 + 32 * i, 314), fill=color)
    d.text((1074, 281), "decoder.py  —  synthetic data", font=MONO(28), fill="#94a3b8")
    code = [
        "parts = [packets[i] for i in sorted(packets)]",
        "raw = zlib.decompress(b''.join(parts), 2*w*h + 1)",
        "rgb = rgb555(raw); canvas.paste(rgb, (x, top))",
        "decoder.flush(now)  # keep FIRST order",
        "window.tick()       # draw the next patch",
    ]
    active = step - 4 if 4 <= step <= 6 else -1
    for i, line in enumerate(code):
        y = 370 + i * 102
        if i == active:
            d.rounded_rectangle((934, y - 9, 1818, y + 67), radius=14, fill="#14304b", outline="#22d3ee", width=2)
        d.text((956, y), f"{i + 1:02d}", font=MONO(31), fill="#64748b")
        d.text((1020, y), line, font=MONO(31), fill="#67e8f9" if i == active else "#cbd5e1")

    # 底部：只在后面几步变化的进度条。
    if step >= 7:
        pct = [22, 38, 55, 71, 86, 100][step - 7] if step <= 12 else 100
    else:
        pct = 0
    d.rounded_rectangle((82, 938, 1838, 1028), radius=24, fill="#111c32", outline="#243653", width=2)
    d.text((118, 960), "离线回放进度", font=CN(30), fill="#cbd5e1")
    d.rounded_rectangle((420, 965, 1500, 999), radius=17, fill="#1e293b")
    if pct:
        d.rounded_rectangle((420, 965, 420 + int(1080 * pct / 100), 999), radius=17, fill="#22d3ee")
    d.text((1550, 953), f"{pct:3d}%", font=BOLD(38), fill="#e2e8f0")
    d.text((932, 1028), "全部内容由 tools/make_demo.py 合成 · 不含真实课堂数据", font=CN(24), fill="#64748b", anchor="ma")
    return img


def rgb555_bytes(img: Image.Image) -> bytes:
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    p = ((a[:, :, 0] >> 3) << 10) | ((a[:, :, 1] >> 3) << 5) | (a[:, :, 2] >> 3)
    # 协议每行从下往上存放。转成小端字节。
    return p[::-1].astype("<u2").tobytes()


def make_patch(rect: tuple[int, int, int, int], img: Image.Image, image_id: int, chunk_size: int = 1200):
    """把区域裁成 RGB555，zlib 压缩，再按 FIRST(2)/MIDDLE(3)/LAST(4) 切片。"""
    x, y, w, h = rect
    raw = rgb555_bytes(img.crop((x, y, x + w, y + h)))
    comp = zlib.compress(raw, 6)
    chunks = [comp[i : i + chunk_size] for i in range(0, len(comp), chunk_size)]
    count = len(chunks)
    out: list[bytes] = []
    for n, data in enumerate(chunks, 1):
        k = 2 if n == 1 else 4 if n == count else 3
        if k == 2:
            buf = bytearray(96)
            buf[0] = 1
            buf[1] = 2
            struct.pack_into("<H", buf, 2, image_id)
            struct.pack_into("<I", buf, 4, len(buf) + len(data))
            struct.pack_into("<H", buf, 8, 1)
            struct.pack_into("<I", buf, 12, len(raw) + 40)
            struct.pack_into("<I", buf, 16, W)
            struct.pack_into("<I", buf, 20, H)
            struct.pack_into("<I", buf, 28, x)               # 左边
            struct.pack_into("<I", buf, 32, H - y - h)       # 下边（bottom-origin）
            struct.pack_into("<I", buf, 36, x + w)           # 右边
            struct.pack_into("<I", buf, 40, H - y)           # 上边（bottom-origin）
            struct.pack_into("<I", buf, 56, 40)
            struct.pack_into("<I", buf, 60, w)
            struct.pack_into("<I", buf, 64, h)
            struct.pack_into("<I", buf, 68, 0x00100001)
            buf[72:76] = b"zlib"
            struct.pack_into("<I", buf, 76, len(comp))
            payload = bytes(buf) + data
        else:
            buf = bytearray(12)
            buf[0] = 1
            buf[1] = k
            struct.pack_into("<H", buf, 2, image_id)
            struct.pack_into("<I", buf, 4, len(buf) + len(data))
            struct.pack_into("<H", buf, 8, n)
            payload = bytes(buf) + data
        out.append(payload)
    return out


def difference_bbox(old: Image.Image, new: Image.Image) -> tuple[int, int, int, int] | None:
    from PIL import ImageChops

    box = ImageChops.difference(old, new).getbbox()
    if box is None:
        return None
    x0, y0, x1, y1 = box
    return x0, y0, x1 - x0, y1 - y0


def main() -> None:
    frames = [render(i) for i in range(STEPS)]
    times = [0, 650, 1100, 1550, 2200, 2750, 3350, 4050, 4600, 5150, 5700, 6250, 6800, 7500]
    assert len(times) == STEPS
    records: list[tuple[int, bytes]] = []
    patches = 0
    for i, frame in enumerate(frames):
        if i == 0:
            rect = (0, 0, W, H)
            packets = make_patch(rect, frame, 20000)
        else:
            rect = difference_bbox(frames[i - 1], frame)
            assert rect is not None, f"步骤 {i} 的画面没有变化"
            packets = make_patch(rect, frame, 20000 + i)
        print(f"update {i:02d} t={times[i]:4d}ms rect={rect} packets={len(packets)} sizes={[len(p) for p in packets]}")
        for packet in packets:
            records.append((times[i], packet))
        patches += 1
    with (ROOT / "demo.bin").open("wb") as f:
        for ms, packet in records:
            f.write(struct.pack("<IH", ms, len(packet)))
            f.write(packet)
    frames[-1].save(ROOT / "docs" / "demo.png")
    print(f"Wrote demo.bin: {patches} complete synthetic updates, {len(records)} UDP payloads, {(ROOT / 'demo.bin').stat().st_size} bytes")


if __name__ == "__main__":
    main()
