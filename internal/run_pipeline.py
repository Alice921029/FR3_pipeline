"""Single entry point: reference RGB -> TRELLIS -> metric model -> templates -> SAM-6D."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
CODE = Path(__file__).resolve().parent


def resolve_config(config_path, settings_path):
    from fr3.io import read_json, file_path, positive, load_query, load_mask, load_mesh
    from PIL import Image
    import re
    config_path, settings_path = Path(config_path).resolve(), Path(settings_path).resolve()
    job, settings = read_json(config_path), read_json(settings_path)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job.get("name", "")):
        raise ValueError("job.name must contain 1..80 letters, digits, _ or -")
    for key in ("sam6d_python", "sam6d_root", "blender", "trellis_python", "trellis_root"):
        settings[key] = str(file_path(settings[key], settings_path.parent))
    batch = settings.get("pem_batch_size", 2)
    if isinstance(batch, bool) or not isinstance(batch, int) or not 1 <= batch <= 16:
        raise ValueError("pem_batch_size must be an integer 1..16")
    settings["pem_batch_size"] = batch
    for key in ("sam6d_python", "blender"):
        if not Path(settings[key]).is_file():
            raise FileNotFoundError(settings[key])
    code = Path(settings["sam6d_root"])
    for rel in ("Instance_Segmentation_Model/run_inference_custom.py", "Pose_Estimation_Model/run_inference_custom.py",
                "Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy",
                "Instance_Segmentation_Model/checkpoints/segment-anything/sam_vit_h_4b8939.pth",
                "Instance_Segmentation_Model/checkpoints/dinov2/dinov2_vitl14_pretrain.pth",
                "Pose_Estimation_Model/checkpoints/sam-6d-pem-base.pth",
                "Pose_Estimation_Model/checkpoints/mae_pretrain_vit_base.pth"):
        if not (code / rel).is_file():
            raise FileNotFoundError(code / rel)
    query = job["query"]
    scale = job.setdefault('scale', {'method': 'depth_fit'})
    default_mode = 'manual' if query.get('mask') or query.get('target_box') or scale.get('method') == 'known_dimension' else 'automatic'
    selection = job.setdefault('target_selection', {'mode': default_mode})
    if selection.get('mode') not in ('automatic', 'manual'):
        raise ValueError('target_selection.mode must be automatic or manual')
    automatic = selection['mode'] == 'automatic'
    if automatic:
        # Automatic mode must not silently consume scene masks or old GUI boxes.
        query['mask'], query['target_box'] = None, None
        if scale.get('method') != 'depth_fit':
            raise ValueError('Automatic mode calibrates scale from scene depth; use scale.method=depth_fit')
    for key in ("rgb", "depth", "camera", "mask"):
        if query.get(key):
            query[key] = str(file_path(query[key], config_path.parent))
    rgb, _, _ = load_query(query)
    if query.get("mask"):
        load_mask(query["mask"], rgb.shape[:2])
    box = query.get("target_box")
    if box is not None:
        import numpy as np
        if len(box) != 4 or not np.isfinite(box).all() or not (0 <= box[0] < box[2] <= rgb.shape[1] and 0 <= box[1] < box[3] <= rgb.shape[0]):
            raise ValueError("target_box must be [x1,y1,x2,y2] in original RGB pixel coordinates")
    scale = job["scale"]
    if scale.get("method") == "known_dimension":
        positive(scale.get("size_mm"), "size_mm")
        if scale.get("axis", "longest") not in ("x", "y", "z", "longest"):
            raise ValueError("Invalid scale.axis")
    elif scale.get("method") == "depth_fit":
        if not automatic and not query.get("mask") and not box:
            raise ValueError("depth_fit requires query.mask or query.target_box to identify the object")
    else:
        raise ValueError("scale.method must be known_dimension or depth_fit")
    if automatic and not job.get('reference_images'):
        raise ValueError('Automatic mode needs the target-object modeling RGB separately from the scene RGB-D.')
    refs = job.get("reference_images") or ([] if job.get('existing_mesh') else [query['rgb']])
    job["reference_images"] = [str(file_path(p, config_path.parent)) for p in refs]
    masks = job.get("reference_masks") or []
    if masks and len(masks) != len(refs):
        raise ValueError("reference_masks must be empty or match reference_images one-to-one")
    job["reference_masks"] = [str(file_path(p, config_path.parent)) for p in masks]
    for i, path in enumerate(job["reference_images"]):
        with Image.open(path) as image:
            image.load()
            if masks:
                load_mask(job["reference_masks"][i], (image.height, image.width))
    if job.get("existing_mesh"):
        job["existing_mesh"] = str(file_path(job["existing_mesh"], config_path.parent))
        load_mesh(job["existing_mesh"])
    else:
        if not 1 <= len(refs) <= 16:
            raise ValueError("Provide 1..16 reference RGB/RGBA images of the same object")
        for key, rel in (("trellis_python", ""), ("trellis_root", "trellis_weights.json")):
            if not (Path(settings[key]) / rel if rel else Path(settings[key])).is_file():
                raise FileNotFoundError(settings[key] + "/" + rel)
    steps = job.get("trellis", {}).get("steps", 12)
    if isinstance(steps, bool) or not isinstance(steps, int) or not max(1, len(refs)) <= steps <= 100:
        raise ValueError("trellis.steps must be an integer >= number of reference images and <=100")
    color = job.get("template_color_rgb")
    if color is not None:
        import numpy as np
        if len(color) != 3 or not np.isfinite(color).all() or any(x < 0 or x > 1 for x in color):
            raise ValueError("template_color_rgb must contain three values in [0,1]")
    return job, settings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    p.add_argument("--check", action="store_true", help="Validate files/configuration without model inference")
    p.add_argument("--prepare-only", action="store_true", help="Generate/scale mesh, skip templates and SAM-6D")
    p.add_argument("--output", type=Path, help="New directory only; existing runs are never overwritten")
    a = p.parse_args()
    from fr3.io import write_json, read_json, sha256, load_query, load_mask, load_mesh
    job, settings = resolve_config(a.config, a.settings)
    if a.check:
        print("INPUT CHECK PASSED (no CUDA/model inference performed)")
        return
    out = (a.output or ROOT / "runs" / (datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + job["name"])).resolve()
    out.mkdir(parents=True, exist_ok=False)
    print("OUTPUT " + str(out), flush=True)
    status = {"completed": False, "started_utc": datetime.now(timezone.utc).isoformat(),
              "current_stage": "snapshot_inputs", "timings_seconds": {}, "input_config": str(a.config.resolve()),
              "output": str(out), "ground_truth_used_for_pose_selection": False}
    status['target_selection'] = job['target_selection']['mode']

    def save():
        write_json(out / "run_status.json", status)

    def run(stage, command, extra=None):
        status["current_stage"] = stage
        save()
        from fr3.runtime import model_environment
        env = model_environment(command[0]) if stage in ('reference_foreground', 'target_mask', 'auto_target', 'trellis', 'segment', 'pose') else os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="4")
        env["PYTHONPATH"] = str(CODE) + os.pathsep + env.get("PYTHONPATH", "")
        if extra:
            env.update({k: str(v) for k, v in extra.items()})
        start = time.perf_counter()
        print("START " + stage, flush=True)
        with (out / (stage + ".log")).open("w", encoding="utf-8") as log:
            proc = subprocess.Popen([str(x) for x in command], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                for line in proc.stdout:
                    log.write(line)
                    log.flush()
                    if stage not in ('templates', 'bootstrap_templates') or any(s in line for s in ("TEMPLATE", "Error", "Traceback")):
                        print(line.rstrip(), flush=True)
                if proc.wait():
                    raise RuntimeError(stage + " failed; see " + str(out / (stage + ".log")))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
        status["timings_seconds"][stage] = round(time.perf_counter() - start, 3)
        save()

    save()
    try:
        import numpy as np
        from PIL import Image
        # Copy input bytes before launching either model, for reproducible, independent runs.
        inputs = out / "inputs"
        inputs.mkdir()
        hashes = {}

        def snapshot(path, name):
            target = inputs / (name + Path(path).suffix.lower())
            shutil.copy2(path, target)
            hashes[name] = {"source": str(path), "sha256": sha256(target)}
            return str(target)

        for key in ("rgb", "depth", "camera", "mask"):
            if job["query"].get(key):
                job["query"][key] = snapshot(job["query"][key], "query_" + key)
        for key in ("reference_images", "reference_masks"):
            job[key] = [snapshot(path, key + "_%02d" % i) for i, path in enumerate(job[key])]
        if job.get("existing_mesh"):
            # Import external geometry to PLY so its material sidecars cannot disappear mid-run.
            source = Path(job["existing_mesh"])
            if job.get("template_color_rgb") is None:
                for metadata in (source.parent / "generation.json", source.parent / "model_info.json"):
                    if metadata.is_file():
                        job["template_color_rgb"] = read_json(metadata).get("representative_rgb")
                        if job["template_color_rgb"] is not None:
                            break
            mesh = load_mesh(job["existing_mesh"])
            hashes["existing_mesh"] = {"source": job["existing_mesh"], "sha256": sha256(job["existing_mesh"])}
            job["existing_mesh"] = str(inputs / "existing_mesh.ply")
            mesh.export(job["existing_mesh"])
        write_json(out / "input_manifest.json", hashes)
        write_json(out / "settings.resolved.json", settings)
        write_json(out / "job.resolved.json", job)
        rgb, depth, K = load_query(job["query"])
        query_dir = out / "query"
        query_dir.mkdir()
        Image.fromarray(rgb).save(query_dir / "rgb.png")
        Image.fromarray(np.rint(depth).astype(np.uint16)).save(query_dir / "depth.png")
        write_json(query_dir / "camera.json", {"cam_K": K.flatten().tolist(), "depth_scale": 1.0})
        code = Path(settings["sam6d_root"])
        worker = [settings["sam6d_python"], CODE / "fr3/sam_worker.py", "--code", code]
        if job['target_selection']['mode'] == 'automatic' and not job.get('existing_mesh'):
            opaque = []
            for index, path in enumerate(job['reference_images']):
                with Image.open(path) as image:
                    if image.mode != 'RGBA' or image.getchannel('A').getextrema()[0] == 255:
                        opaque.append((index, path))
            if opaque and not job.get('reference_masks'):
                run('reference_foreground', worker + ['--mode', 'reference', '--images'] + [p for _,p in opaque] +
                    ['--output', out/'reference_foreground'])
                manifest = read_json(out/'reference_foreground/manifest.json')
                for (index, _), item in zip(opaque, manifest['images']):
                    job['reference_images'][index] = item['image']
                write_json(out/'job.resolved.json', job)
        mask_path = job["query"].get("mask")
        if not mask_path and job["query"].get("target_box"):
            mask_path = query_dir / "target_mask.png"
            run("target_mask", worker + ["--mode", "mask", "--rgb", query_dir / "rgb.png", "--output", mask_path,
                    "--box"] + job["query"]["target_box"])
        from fr3.jobs import isolate_shared_reference
        derived = isolate_shared_reference(job, job['query']['rgb'], mask_path, inputs)
        if derived:
            write_json(out / 'derived_references.json', derived)
            write_json(out / 'job.resolved.json', job)
        if job.get("existing_mesh"):
            mesh_path = Path(job["existing_mesh"])
        else:
            run("trellis", [settings["trellis_python"], CODE / "fr3/trellis_worker.py", "--job", out / "job.resolved.json",
                "--settings", out / "settings.resolved.json", "--output", out / "generation"])
            mesh_path = out / "generation/raw_mesh.ply"
        status["current_stage"] = "scale"
        print('START scale', flush=True)
        save()
        mesh = load_mesh(mesh_path)
        center = mesh.bounds.mean(0)
        mesh.vertices -= center
        color = job.get('template_color_rgb')
        if color is None and (out/'generation/generation.json').is_file():
            color = read_json(out/'generation/generation.json')['representative_rgb']
        color = color if color is not None else [0.65, 0.65, 0.65]
        from fr3.scale import known_dimension, fit_depth
        if job['target_selection']['mode'] == 'automatic':
            bootstrap = out/'bootstrap'
            bootstrap.mkdir()
            proxy = bootstrap/'model_source_units.ply'
            mesh.export(proxy)
            poses = code/'Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy'
            run('bootstrap_templates', [settings['blender'], '--background', '--threads', '4', '--python-exit-code', '1',
                 '--python', CODE/'fr3/render_templates.py'],
                {'FR3_CAD': proxy, 'FR3_POSES': poses, 'FR3_TEMPLATE_OUTPUT': bootstrap/'templates',
                 'FR3_COLOR': ','.join(map(str, color)), 'FR3_XYZ_UNITS': 'source_mesh_units_not_metric'})
            references = sorted((out/'generation').glob('reference_*.png')) or job['reference_images']
            run('auto_target', worker + ['--mode', 'locate', '--rgb', query_dir/'rgb.png',
                '--templates', bootstrap/'templates', '--references'] + list(references) + ['--output', out/'auto_target'])
            from fr3.auto_scale import fit_automatic
            status['current_stage'] = 'auto_scale'
            print('START auto_scale', flush=True)
            save()
            started = time.perf_counter()
            factor, report, mask_path = fit_automatic(mesh, depth, K, out/'auto_target', job['scale'])
            status['timings_seconds']['auto_scale'] = round(time.perf_counter()-started, 3)
            shutil.copy2(mask_path, query_dir/'target_mask.png')
            mask_path = query_dir/'target_mask.png'
            selected = load_mask(mask_path, depth.shape)
            overlay = rgb.copy()
            overlay[selected] = (0.7*rgb[selected] + 0.3*np.array([30, 230, 80])).astype(np.uint8)
            Image.fromarray(overlay).save(out/'auto_target/selected_target.png')
            job['query']['mask'] = str(mask_path)
            write_json(out/'job.resolved.json', job)
        elif job["scale"]["method"] == "known_dimension":
            factor, report = known_dimension(mesh, job["scale"])
        else:
            factor, report = fit_depth(mesh, depth, K, load_mask(mask_path, depth.shape), job["scale"])
        report.update(source_center=center.tolist(), source_to_mm_scale=factor,
                      model_extents_mm=(mesh.extents * factor).tolist(),
                      source_to_model_mm=[[factor, 0, 0, -factor*center[0]], [0, factor, 0, -factor*center[1]],
                                          [0, 0, factor, -factor*center[2]], [0, 0, 0, 1]],
                      model_frame="Original mesh axes; origin at source bounding-box center; millimeters")
        write_json(out / "scale_report.json", report)
        if report.get("accepted") is False:
            raise ValueError("RGB-D scale quality checks failed; see scale_report.json. Improve mask/views or supply a measured dimension.")
        cad = out / "cad"
        cad.mkdir()
        mesh.vertices *= factor
        mesh.export(cad / "model_mm.ply")
        preview = mesh.copy()
        preview.apply_scale(0.001)
        preview.export(cad / "model_m.glb")
        write_json(cad / "model_info.json", {"sha256": sha256(cad / "model_mm.ply"), "units": "mm", "extents": mesh.extents.tolist(), "representative_rgb":color})
        if a.prepare_only:
            status["current_stage"] = "prepared"
            status["prepared"] = True
        else:
            poses = code / "Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy"
            key = sha256(cad / "model_mm.ply") + sha256(CODE / "fr3/render_templates.py") + sha256(poses) + str(color) + sha256(settings["blender"])
            import hashlib
            cache = ROOT / "cache/templates" / hashlib.sha256(key.encode()).hexdigest()
            required = [cache / ("%s_%d.%s" % (prefix, i, ext)) for i in range(42)
                        for prefix, ext in (("rgb", "png"), ("mask", "png"), ("xyz", "npy"))]
            manifest = cache / "template_manifest.json"
            from fr3.templates import validate_templates
            cached = False
            if manifest.is_file() and all(p.is_file() for p in required):
                try:
                    validate_templates(cache, mesh.bounds, verify_hashes=True)
                    cached = True
                except (ValueError, OSError):
                    pass
            if not cached:
                cache.mkdir(parents=True, exist_ok=True)
                run("templates", [settings["blender"], "--background", "--threads", "4", "--python-exit-code", "1",
                     "--python", CODE / "fr3/render_templates.py"],
                    {"FR3_CAD": cad / "model_mm.ply", "FR3_POSES": poses, "FR3_TEMPLATE_OUTPUT": cache,
                     "FR3_COLOR": ",".join(map(str, color))})
                validate_templates(cache, mesh.bounds, verify_hashes=False)
            shutil.copytree(cache, out / "templates")
            status["templates_cached"] = cached
            common = ["--output_dir", out, "--cad_path", cad / "model_mm.ply", "--rgb_path", query_dir / "rgb.png",
                      "--depth_path", query_dir / "depth.png", "--cam_path", query_dir / "camera.json"]
            run("segment", worker + ["--mode", "segment", "--segmentor_model", "sam"] + common)
            from fr3.results import restrict_target
            if mask_path:
                restrict_target(out, load_mask(mask_path, depth.shape))
            run("pose", worker + ["--mode", "pose", "--batch-size", settings["pem_batch_size"]] + common +
                ["--seg_path", out / "sam6d_results/detection_ism.json"])
            from fr3.results import summarize
            status["current_stage"] = "validate_pose"
            print('START validate_pose', flush=True)
            save()
            summarize(out, K, mesh, depth, load_mask(mask_path, depth.shape) if mask_path else None)
            status["current_stage"] = "complete"
            status["completed"] = True
        status["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save()
        if status["completed"]:
            write_json(ROOT / "runs/latest_success.json", {"output": str(out)})
        print("PIPELINE " + ("COMPLETE" if status["completed"] else "PREPARED ONLY") + " " + str(out), flush=True)
    except BaseException as exc:
        status.update(error=type(exc).__name__ + ": " + str(exc), failed_stage=status["current_stage"],
                      finished_utc=datetime.now(timezone.utc).isoformat())
        save()
        raise
    finally:
        from fr3.report import write_report
        try:
            write_report(out)
        except Exception as report_error:
            print('Could not write readable report: ' + str(report_error), file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
