"""Render a silent side-by-side MP4 and a compact README GIF from a fresh physical run."""

import argparse
from pathlib import Path

import imageio_ffmpeg
import mujoco as mj
import numpy as np
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

from beltpick.engine import Lab
from beltpick.settings import Case
from beltpick.vision import Detector

BG = "#0c1826"
PANEL = "#1d2532"
FG = "#f3f7fb"
MUTE = "#b3c8d9"
MINT = "#68e3c5"
GOLD = "#ffc671"


def font(size, bold=False):
    path = font_manager.findfont(
        font_manager.FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal")
    )
    return ImageFont.truetype(path, size)


def view(renderer, d, at, distance, az, el, size):
    cam = mj.MjvCamera()
    cam.type = mj.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = at
    cam.azimuth = az
    cam.elevation = el
    cam.distance = distance
    renderer.update_scene(d, camera=cam)
    return Image.fromarray(renderer.render()).resize(size, Image.Resampling.LANCZOS)


def render(lab, case, out):
    out.mkdir(exist_ok=True, parents=True)
    video = imageio_ffmpeg.write_frames(
        str(out / "pick.mp4"),
        (1280, 720),
        fps=25,
        codec="libx264",
        pix_fmt_out="yuv420p",
        quality=8,
        macro_block_size=16,
        ffmpeg_log_level="error",
    )
    large = font(28, True)
    body = font(20, True)
    label = font(16, True)
    small = font(15)
    demo = []
    detector = None
    video.send(None)
    with mj.Renderer(lab.model, 800, 1200) as renderer:

        def capture(m, d, r, rgb):
            nonlocal detector
            t = r["t"]
            if round(t * 100) % 4:
                return
            if detector is None:
                detector = Detector(rgb)
            panel = Image.new("RGB", (1280, 720), BG)
            draw = ImageDraw.Draw(panel)
            draw.text((27, 19), "BeltPick", font=large, fill=MINT)
            draw.text((190, 26), "RGB-GUIDED DYNAMIC SORTING", font=body, fill=FG)
            draw.text(
                (1252, 29),
                f"Franka Panda    /    MuJoCo    /    Seed {case.seed}",
                font=small,
                fill=MUTE,
                anchor="ra",
            )
            wide = view(renderer, d, (0.28, -0.02, 0.268), 1.50, 139, -36, (808, 538))
            panel.paste(wide, (24, 74))
            tcp = (r["tx"], r["ty"], r["tz"] + 0.025)
            zoom = view(renderer, d, tcp, 0.326, 195, -16, (406, 270))
            panel.paste(zoom, (850, 74))
            draw.rectangle((850, 74, 1005, 101), fill=BG)
            draw.text((860, 78), "GRIPPER VIEW", font=label, fill=MINT)
            sensor = Image.fromarray(rgb)
            hit = detector.detect(rgb, t)
            if hit is not None:
                x, y = hit.pixel
                ImageDraw.Draw(sensor).rectangle(
                    (x - 17, y - 15, x + 17, y + 15), outline="#fcca4c", width=3
                )
            panel.paste(sensor.resize((406, 266), Image.Resampling.LANCZOS), (850, 346))
            draw.rectangle((850, 346, 1256, 373), fill=BG)
            draw.text(
                (860, 349), "RGB CAMERA" if t < 1.75 else "LAST RGB FRAME", font=label, fill=MUTE
            )
            draw.text((1246, 349), f"{case.delay_ms} ms delay", font=small, fill=GOLD, anchor="ra")
            draw.rounded_rectangle((40, 90, 258, 128), radius=8, fill=BG)
            draw.text((54, 98), r["phase"].upper(), font=label, fill=MINT)
            draw.text((244, 98), f"{t:.2f} s", font=small, fill=FG, anchor="ra")
            for x, k, value in [
                (26, "POLICY", "Kalman + servo"),
                (354, "BELT SPEED", f"{case.speed:.2f} m/s"),
                (605, "JAW OPENING", f"{1000 * r['gap']:.1f} mm"),
                (857, "BLOCK HEIGHT", f"{1000 * r['z']:.1f} mm"),
                (1113, "CONTACT", "Both pads" if r["held"] else "Free"),
            ]:
                draw.text((x, 630), k, font=small, fill=MUTE)
                draw.text(
                    (x, 651), value, font=body, fill=MINT if k == "CONTACT" and r["held"] else FG
                )
            draw.rectangle((26, 697, 1254, 702), fill="#284056")
            draw.rectangle((26, 697, 26 + 1228 * min(1, t / 7.32), 702), fill=MINT)
            video.send(np.asarray(panel).tobytes())
            if round(t * 100) % 8 == 0:
                demo.append(panel.resize((864, 486), Image.Resampling.LANCZOS))
            if abs(t - 2.56) < 0.005:
                panel.save(out / "pick.png")

        try:
            score, _, _ = lab.run(case, capture)
        finally:
            video.close()
    print(score["outcome"], score["close_error_m"])
    # Use one palette for the entire animation to avoid flicker on a flat background.
    swatch = Image.new("RGB", (864, 486 * 5))
    for i, f in enumerate([0, 21, 32, 52, len(demo) - 1]):
        swatch.paste(demo[f], (0, i * 486))
    palette = swatch.quantize(colors=220)
    frames = [p.quantize(palette=palette, dither=Image.Dither.NONE) for p in demo]
    frames[0].save(
        out / "pick.gif",
        append_images=frames[1:],
        save_all=True,
        loop=0,
        duration=[80] * (len(frames) - 1) + [700],
        optimize=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("media"))
    args = parser.parse_args()
    with Lab() as lab:
        render(lab, Case(1220, 0.10, 200), args.out)
