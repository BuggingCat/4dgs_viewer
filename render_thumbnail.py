"""Render a saved Brush camera, then proportionally crop a square thumbnail."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
from gsplat import rasterization
from PIL import Image
from plyfile import PlyData
from scipy.spatial.transform import Rotation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", default="apple")
    parser.add_argument("--frame", type=int, default=4)
    parser.add_argument("--zoom", type=float, default=1.0)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--anchor-y", type=float, default=0.5)
    args = parser.parse_args()
    if args.zoom < 1 or args.size < 1:
        parser.error("zoom must be >= 1 and size must be positive")
    if not 0 <= args.anchor_y <= 1:
        parser.error("anchor-y must be between 0 and 1")
    scene = Path(__file__).resolve().parent / "data" / args.scene
    metadata = Path(__file__).resolve().parent / "scenes" / args.scene
    camera = json.loads((metadata / "camera.json").read_text())
    width = round(camera["viewport"]["width"])
    height = round(camera["viewport"]["height"])
    vertices = np.concatenate([
        PlyData.read(scene / "background.ply")["vertex"].data,
        PlyData.read(scene / f"foreground/{args.frame:04d}.ply")["vertex"].data,
    ])

    def values(names):
        return torch.tensor(np.column_stack([vertices[n] for n in names]),
                            dtype=torch.float32, device="cuda")

    means = values(["x", "y", "z"])
    quats = values([f"rot_{i}" for i in range(4)])  # PLY stores wxyz.
    scales = values([f"scale_{i}" for i in range(3)]).exp()
    opacity = values(["opacity"]).squeeze(-1).sigmoid()
    colors = values([f"f_dc_{i}" for i in range(3)])[:, None, :]

    pose = np.eye(4)
    pose[:3, :3] = Rotation.from_quat(camera["rotation_xyzw"]).as_matrix()
    pose[:3, 3] = camera["position"]
    model = np.eye(4)
    model[:3, :] = np.array(camera["model_local_to_world"]).reshape(4, 3).T
    view = torch.tensor(np.linalg.inv(pose) @ model, device="cuda", dtype=torch.float32)[None]

    # Match Brush's fit-to-viewport rule, rather than using both raw FOVs
    # unchanged for a non-square output.
    tx = np.tan(camera["fov_x_radians"] / 2)
    ty = np.tan(camera["fov_y_radians"] / 2)
    focal = height / (2 * ty) if width / height > tx / ty else width / (2 * tx)
    K = torch.tensor([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]],
                     device="cuda", dtype=torch.float32)[None]
    with torch.inference_mode():
        rgb, _, _ = rasterization(means, quats, scales, opacity, colors,
                                  view, K, width, height, sh_degree=0,
                                  backgrounds=torch.ones((1, 3), device="cuda"))
    pixels = (rgb[0].clamp(0, 1).cpu().numpy() * 255).round().astype(np.uint8)
    full = Image.fromarray(pixels)
    full.save(scene / "preview.png")
    size = round(min(width, height) / args.zoom)
    if size < 1:
        parser.error("zoom is too large")
    left, top = (width - size) // 2, round((height - size) * args.anchor_y)
    thumbnail = full.crop((left, top, left + size, top + size))
    assert np.array_equal(np.asarray(thumbnail), pixels[top:top+size, left:left+size])
    thumbnail = thumbnail.resize((args.size, args.size), Image.Resampling.LANCZOS)
    thumbnail.save(metadata / "thumbnail.png")
    print(f"Rendered {len(vertices)} Gaussians at {width}x{height}; square crop {size}x{size} -> {args.size}x{args.size}, no aspect distortion")


if __name__ == "__main__":
    main()
