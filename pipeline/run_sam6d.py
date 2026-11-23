"""Known CAD + scene RGB-D -> SAM-6D 6D pose.

Stages (each model stage runs in the SAM-6D Python and writes <stage>.log):
  inputs     copy inputs, depth -> 1 mm uint16 PNG, CAD -> centered millimeter PLY (+ textured OBJ when the CAD has a texture)
  target     (optional) SAM mask from target.box, or the given target.mask
  templates  Blender renders 42 SAM-6D template views (rgb/mask/xyz in mm), with the CAD texture or one
             representative color; cached by the hash of everything that determines the pixels
  segment    SAM-6D ISM -> sam6d_results/detection_ism.json (restricted to the target when given)
  pose       SAM-6D PEM -> sam6d_results/detection_pem.json
  validate   RGB-D consistency checks -> pose.json, pose_overlay.png, pose_validation.json
"""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

PIPELINE = Path(__file__).resolve().parent
ROOT = PIPELINE.parent
MODEL_STAGES = ("target_mask", "segment", "pose")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--job", required=True, type=Path, help="job.json (see samples/*/job.json)")
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    p.add_argument("--check", action="store_true", help="Validate inputs and settings only; no GPU/model inference")
    p.add_argument("--output", type=Path, help="New output directory (default runs/<time>_<name>)")
    a = p.parse_args(argv)
    sys.path.insert(0, str(PIPELINE))
    from fr3.io import write_json, read_json, sha256, load_query, load_mask, load_mesh
    from fr3.job import resolve_job, resolve_settings
    from fr3.cad import prepare_cad, texture_status
    job = resolve_job(a.job)
    settings = resolve_settings(a.settings)
    if a.check:
        used, reason = texture_status(load_mesh(job["cad"]["path"]), job["cad"]["texture"])
        print("CAD TEXTURE: " + ("used for the templates" if used else "not used (%s)" % reason))
        if not used and job["cad"]["texture"] != "off":
            print("WARNING: no CAD texture; templates fall back to one color. A textured CAD (OBJ+MTL+image or GLB) is recommended.")
        print("INPUT CHECK PASSED: %s (no GPU/model inference performed)" % job["name"])
        return None
    out = (a.output or ROOT / "runs" / (datetime.now().strftime("%Y%m%d_%H%M%S_") + job["name"])).resolve()
    out.mkdir(parents=True, exist_ok=False)
    print("OUTPUT " + str(out), flush=True)
    status = {"completed": False, "started_utc": datetime.now(timezone.utc).isoformat(), "current_stage": "inputs",
              "timings_seconds": {}, "job": str(a.job.resolve()), "output": str(out),
              "ground_truth_used_for_pose_selection": False}

    def save():
        write_json(out / "run_status.json", status)

    def run(stage, command, extra=None):
        status["current_stage"] = stage
        save()
        from fr3.runtime import model_environment
        env = model_environment(command[0]) if stage in MODEL_STAGES else os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="4")
        env["PYTHONPATH"] = str(PIPELINE) + os.pathsep + env.get("PYTHONPATH", "")
        env.update({k: str(v) for k, v in (extra or {}).items()})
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
                    if stage != "templates" or any(s in line for s in ("TEMPLATE", "Error", "Traceback")):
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
        # 1. Snapshot inputs so every run is reproducible and independent of later file edits.
        inputs = out / "inputs"
        inputs.mkdir()
        manifest = {}

        def snapshot(path, name):
            target = inputs / (name + Path(path).suffix.lower())
            shutil.copy2(path, target)
            manifest[name] = {"source": str(path), "sha256": sha256(target)}
            return str(target)

        for key in ("rgb", "depth", "camera"):
            job["scene"][key] = snapshot(job["scene"][key], "scene_" + key)
        if job["target"]["mask"]:
            job["target"]["mask"] = snapshot(job["target"]["mask"], "target_mask")
        cad_source = Path(job["cad"]["path"])
        job["cad"]["path"] = snapshot(job["cad"]["path"], "cad")
        write_json(out / "input_manifest.json", manifest)
        write_json(out / "settings.resolved.json", settings)
        write_json(out / "job.resolved.json", job)
        rgb, depth, K = load_query(job["scene"])
        query = out / "query"
        query.mkdir()
        Image.fromarray(rgb).save(query / "rgb.png")
        Image.fromarray(np.rint(depth).astype(np.uint16)).save(query / "depth.png")
        write_json(query / "camera.json", {"cam_K": K.flatten().tolist(), "depth_scale": 1.0})
        # CAD -> millimeters, origin at bounding-box center (required by the template renderer and SAM-6D).
        # Load from the original location so an OBJ finds its MTL and texture images next to it.
        cad = out / "cad"
        mesh, model_info = prepare_cad(cad_source, job["cad"]["units"], job["cad"]["texture"], cad)
        center = np.asarray(model_info["cad_center_offset_mm"])
        textured = model_info["texture_used"]
        color = job.get("template_color_rgb") or [0.65, 0.65, 0.65]
        model_info["template_color_rgb"] = None if textured else color
        write_json(cad / "model_info.json", model_info)
        status["template_appearance"] = ("CAD texture %dx%d" % tuple(model_info["texture_size"]) if textured
                                         else "single color " + str(color))
        print("CAD TEXTURE: " + ("used (%dx%d)" % tuple(model_info["texture_size"]) if textured
                                  else "not used (%s); single template color %s" % (model_info["texture_not_used_reason"], color)),
              flush=True)
        if not textured and job["cad"]["texture"] != "off":
            print("WARNING: no CAD texture; templates fall back to one color. A textured CAD (OBJ+MTL+image or GLB) is recommended.",
                  flush=True)
        code = Path(settings["sam6d_root"])
        worker = [settings["sam6d_python"], PIPELINE / "fr3/sam_worker.py", "--code", code]
        # 2. Optional target restriction.
        mask_path = job["target"]["mask"]
        if job["target"]["box"]:
            mask_path = query / "target_mask.png"
            run("target_mask", worker + ["--mode", "mask", "--rgb", query / "rgb.png", "--output", mask_path,
                                         "--box"] + list(job["target"]["box"]))
        target = load_mask(mask_path, depth.shape) if mask_path else None
        # 3. Templates, cached by everything that determines their pixels.
        poses = code / "Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy"
        textured_files = ("model_textured.obj", "model_textured.mtl", "model_texture.png")
        appearance = "".join(sha256(cad / name) for name in textured_files) if textured else str(color)
        key = (sha256(cad / "model_mm.ply") + sha256(PIPELINE / "fr3/render_templates.py") + sha256(poses)
               + appearance + sha256(settings["blender"]))
        cache = ROOT / "cache/templates" / hashlib.sha256(key.encode()).hexdigest()
        from fr3.templates import validate_templates
        cached = False
        if (cache / "template_manifest.json").is_file():
            try:
                validate_templates(cache, mesh.bounds, verify_hashes=True)
                cached = True
            except (ValueError, OSError, KeyError):
                pass
        if not cached:
            if cache.exists():
                shutil.rmtree(cache)
            cache.mkdir(parents=True)
            render_env = {"FR3_CAD": cad / "model_mm.ply", "FR3_POSES": poses, "FR3_TEMPLATE_OUTPUT": cache,
                          "FR3_COLOR": ",".join(map(str, color))}
            if textured:
                render_env["FR3_TEXTURED_CAD"] = cad / "model_textured.obj"
            run("templates", [settings["blender"], "--background", "--threads", "4", "--python-exit-code", "1",
                              "--python", PIPELINE / "fr3/render_templates.py"], render_env)
            validate_templates(cache, mesh.bounds, verify_hashes=False)
        shutil.copytree(cache, out / "templates")
        status["templates_cached"] = cached
        # 4. SAM-6D ISM and PEM.
        common = ["--output_dir", out, "--cad_path", cad / "model_mm.ply", "--rgb_path", query / "rgb.png",
                  "--depth_path", query / "depth.png", "--cam_path", query / "camera.json"]
        run("segment", worker + ["--mode", "segment", "--segmentor_model", "sam"] + common)
        from fr3.results import restrict_target, summarize
        if target is not None:
            restrict_target(out, target)
        run("pose", worker + ["--mode", "pose", "--batch-size", settings["pem_batch_size"],
                              "--pointnet2", settings["pointnet2_backend"]] + common +
            ["--seg_path", out / "sam6d_results/detection_ism.json"])
        # 5. Consistency checks and outputs.
        status["current_stage"] = "validate"
        save()
        summarize(out, K, mesh, depth, target, cad_center_mm=center)
        status.update(current_stage="complete", completed=True)
        status["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save()
        print("PIPELINE COMPLETE " + str(out), flush=True)
        return out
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
            print("Could not write report.html: " + str(report_error), file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
