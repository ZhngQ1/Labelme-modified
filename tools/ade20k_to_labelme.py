#!/usr/bin/env python3
"""
Generate LabelMe-style semantic-segmentation annotations from ADE20K metadata.

The script samples ADE20K json annotations, converts each polygon into the
LabelMe schema, and writes the result (including ADE-specific metadata) to an
output directory while preserving the original folder hierarchy.
"""

from __future__ import annotations

import argparse
import json
import pickle
import random
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sample ADE20K annotations and convert them to LabelMe JSON."
    )
    parser.add_argument(
        "--dataset-root",
        type=Path,
        required=True,
        help=(
            "Path to ADE20K_2021_17_01 (directory that contains the 'images' folder) "
            "or directly to the images root/subdirectory you want to sample."
        ),
    )
    parser.add_argument(
        "--index-path",
        type=Path,
        required=True,
        help="Path to index_ade20k.pkl that ships with ADE20K.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory that will receive the converted LabelMe json files.",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=100,
        help="Number of ADE annotations to sample (default: 100).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=1337,
        help="Random seed for reproducible sampling.",
    )
    parser.add_argument(
        "--max-classes",
        type=int,
        default=None,
        help="If set, limit each annotation to at most this many unique classes by randomly subsampling labels.",
    )
    return parser.parse_args()


def build_index_lookup(index_path: Path) -> Dict[str, Dict[str, Any]]:
    """Return a mapping from ADE image path to lightweight metadata."""
    with index_path.open("rb") as fp:
        raw_index = pickle.load(fp, encoding="latin1")

    filenames: Sequence[str] = raw_index.get("filename", [])
    folders: Sequence[str] = raw_index.get("folder", [])
    scenes: Sequence[str] = raw_index.get("scene", [])

    if not (len(filenames) == len(folders) == len(scenes)):
        raise ValueError("index file has inconsistent filename/folder/scene lengths.")

    lookup: Dict[str, Dict[str, Any]] = {}
    for folder, filename, scene in zip(folders, filenames, scenes):
        key = str(Path(folder) / filename)
        lookup[key] = {
            "folder": folder,
            "filename": filename,
            "scene": scene,
        }
    return lookup


def normalize_objects(raw_objects: Any) -> List[Mapping[str, Any]]:
    if isinstance(raw_objects, list):
        return [obj for obj in raw_objects if isinstance(obj, Mapping)]
    if isinstance(raw_objects, Mapping):
        return [raw_objects]
    return []


def polygon_points(polygon: Mapping[str, Sequence[Any]]) -> List[List[float]]:
    xs = polygon.get("x") or []
    ys = polygon.get("y") or []
    if len(xs) < 3 or len(xs) != len(ys):
        return []
    return [[float(x), float(y)] for x, y in zip(xs, ys)]


def to_labelme_dict(
    json_path: Path,
    dataset_root: Path,
    images_root: Path,
    index_lookup: Mapping[str, Dict[str, Any]],
    rng: random.Random | None = None,
    max_classes: int | None = None,
) -> Tuple[Dict[str, Any], str]:
    dataset_root_name = dataset_root.name
    with json_path.open("r", encoding="utf-8") as fp:
        raw = json.load(fp)

    annotation: Mapping[str, Any] = raw.get("annotation", {})
    image_folder = annotation.get("folder", "")
    image_filename = annotation.get("filename") or json_path.with_suffix(".jpg").name
    image_rel = Path(image_folder) / image_filename
    imsize = annotation.get("imsize") or []
    image_height = imsize[0] if len(imsize) > 0 else None
    image_width = imsize[1] if len(imsize) > 1 else None

    shapes: List[Dict[str, Any]] = []
    raw_objects = normalize_objects(annotation.get("object"))
    for obj in raw_objects:
        polygon = obj.get("polygon")
        if not isinstance(polygon, Mapping):
            continue
        points = polygon_points(polygon)
        if not points:
            continue
        label = obj.get("raw_name") or obj.get("name") or "unknown"
        shapes.append(
            {
                "label": label,
                "points": points,
                "group_id": obj.get("id"),
                "shape_type": "polygon",
                "flags": {},
            }
        )

    downsampled = False
    if max_classes is not None and max_classes > 0:
        unique_labels = list(dict.fromkeys(shape["label"] for shape in shapes))
        if len(unique_labels) > max_classes:
            if rng is None:
                rng = random.Random()
            kept = set(rng.sample(unique_labels, max_classes))
            shapes = [shape for shape in shapes if shape["label"] in kept]
            downsampled = True

    rel_dir = str(json_path.relative_to(images_root).parent)
    rel_parts = json_path.relative_to(images_root).parts
    dataset_split = rel_parts[0] if rel_parts else ""
    metadata: Dict[str, Any] = {
        "annotation_subdir": rel_dir,
        "image_folder": image_folder,
        "image_scene_tags": annotation.get("scene", []),
        "image_source": annotation.get("source", {}),
        "dataset_split": dataset_split,
    }

    index_key = str(image_rel)
    if index_key in index_lookup:
        metadata["index_scene"] = index_lookup[index_key].get("scene")
        metadata["index_folder"] = index_lookup[index_key].get("folder")

    try:
        ade_relative = str(Path(image_folder).relative_to(dataset_root_name))
    except ValueError:
        ade_relative = image_folder
    metadata["image_subdirectory"] = ade_relative
    if downsampled:
        metadata["max_classes_applied"] = max_classes

    labelme_dict: Dict[str, Any] = {
        "version": "4.0.0",
        "flags": {},
        "shapes": shapes,
        "imagePath": image_filename,
        "imageData": None,
        "imageHeight": image_height,
        "imageWidth": image_width,
        "metadata": metadata,
    }
    return labelme_dict, image_filename


def iter_annotation_files(images_root: Path) -> Iterable[Path]:
    for path in images_root.rglob("*.json"):
        if path.is_file():
            yield path


def main() -> None:
    args = parse_args()
    dataset_root = args.dataset_root.resolve()
    candidate_images_root = dataset_root / "images"
    images_root = candidate_images_root if candidate_images_root.exists() else dataset_root
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    index_lookup = build_index_lookup(args.index_path)
    annotation_files = sorted(iter_annotation_files(images_root))
    if args.sample_size > len(annotation_files):
        raise ValueError(
            f"Sample size {args.sample_size} exceeds total annotations {len(annotation_files)}."
        )

    rng = random.Random(args.seed)
    selected = rng.sample(annotation_files, args.sample_size)

    for annotation_path in selected:
        labelme_dict, image_filename = to_labelme_dict(
            annotation_path,
            dataset_root,
            images_root,
            index_lookup,
            rng,
            args.max_classes,
        )
        out_path = output_dir / annotation_path.relative_to(images_root)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fp:
            json.dump(labelme_dict, fp, indent=2)

        image_src = annotation_path.with_name(image_filename)
        if not image_src.exists():
            image_src = annotation_path.with_suffix(Path(image_filename).suffix)
        if not image_src.exists():
            raise FileNotFoundError(f"Could not locate source image for {annotation_path}")
        image_dst = out_path.with_name(image_filename)
        shutil.copy2(image_src, image_dst)

    print(f"Wrote {len(selected)} annotations into {output_dir}")


if __name__ == "__main__":
    main()
