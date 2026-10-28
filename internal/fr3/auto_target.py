"""Reuse SAM-6D SAM proposals and DINOv2 matching before metric scale is known."""
from pathlib import Path


def isolate_reference(remaining, checkpoint):
    """Single-object modeling photos: automatically extract foreground with SAM."""
    import argparse
    import numpy as np
    import torch
    from PIL import Image
    from segment_anything import sam_model_registry, SamAutomaticMaskGenerator
    from fr3.io import write_json, sha256
    p = argparse.ArgumentParser()
    p.add_argument('--images', nargs='+', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(remaining)
    a.output.mkdir(parents=True, exist_ok=True)
    sam = sam_model_registry['vit_h'](checkpoint=str(checkpoint)).cuda().eval()
    generator = SamAutomaticMaskGenerator(sam, points_per_batch=32, stability_score_thresh=0.97)
    records = []
    for index, path in enumerate(a.images):
        rgb = np.asarray(Image.open(path).convert('RGB')).copy()
        with torch.inference_mode():
            proposals = generator.generate(rgb)
        usable = []
        for candidate in proposals:
            mask = candidate['segmentation']
            if mask.sum() < max(150, mask.size*0.005) or mask.sum() > mask.size*0.95:
                continue
            if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
                continue
            usable.append(candidate)
        if not usable:
            raise ValueError('No complete foreground object found in modeling RGB. Supply a photo with one entire target and some background around it.')
        usable.sort(key=lambda candidate: candidate['area'], reverse=True)
        best = usable[0]
        for other in usable[1:]:
            overlap = (best['segmentation'] & other['segmentation']).sum()/max(1, other['area'])
            if other['area'] > best['area']*0.35 and overlap < 0.1:
                raise ValueError('Modeling photo contains multiple substantial objects; use a separate single-target modeling photo.')
        output = a.output/('reference_%02d.png' % index)
        image = Image.fromarray(rgb).convert('RGBA')
        image.putalpha(Image.fromarray(best['segmentation'].astype(np.uint8)*255))
        image.save(output)
        records.append({'source':str(path), 'source_sha256':sha256(path), 'image':str(output),
                        'area':best['area'], 'sam_predicted_iou':float(best['predicted_iou']),
                        'manual_prompt_used':False})
        print('REFERENCE FOREGROUND %d/%d: automatic SAM mask' % (index+1,len(a.images)), flush=True)
    write_json(a.output/'manifest.json', {'method':'SAM_automatic_foreground', 'images':records})


def locate(remaining):
    import argparse
    import numpy as np
    import torch
    import torch.nn.functional as F
    from PIL import Image, ImageDraw
    from hydra import initialize_config_dir, compose
    from hydra.utils import instantiate
    from utils.bbox_utils import CropResizePad
    from model.utils import Detections
    from fr3.io import write_json

    p = argparse.ArgumentParser()
    p.add_argument('--rgb', required=True)
    p.add_argument('--templates', type=Path, required=True)
    p.add_argument('--references', nargs='+', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(remaining)
    a.output.mkdir(parents=True, exist_ok=True)
    with initialize_config_dir(version_base=None, config_dir=str(Path('configs').resolve())):
        cfg = compose(config_name='run_inference.yaml')
    with initialize_config_dir(version_base=None, config_dir=str(Path('configs/model').resolve())):
        cfg.model = compose(config_name='ISM_sam.yaml')
    cfg.model.segmentor_model.stability_score_thresh = 0.97
    cfg.model.segmentor_model.points_per_batch = 32
    model = instantiate(cfg.model)
    model.descriptor_model.model = model.descriptor_model.model.cuda().eval()
    model.descriptor_model.model.device = torch.device('cuda')
    model.segmentor_model.predictor.model = model.segmentor_model.predictor.model.cuda().eval()
    image = np.asarray(Image.open(a.rgb).convert('RGB')).copy()
    h, w = image.shape[:2]
    with torch.inference_mode():
        proposals = Detections(model.segmentor_model.generate_masks(image))
        areas = (proposals.masks > 0.5).sum((1, 2))
        keep = (areas >= max(150, h*w*0.0005)) & (areas <= h*w*0.65)
        proposals.filter(torch.where(keep)[0])
        if not len(proposals):
            raise ValueError('SAM found no usable object proposals in the scene.')
        masks = (proposals.masks > 0.5).detach().cpu().numpy()
        boxes = proposals.boxes.detach().cpu().numpy()
        query_cls, query_patch = model.descriptor_model.forward(image, proposals)
        templates, alphas, template_boxes = [], [], []
        for i in range(42):
            rgb = np.asarray(Image.open(a.templates/('rgb_%d.png' % i)).convert('RGB')) / 255.
            alpha_image = Image.open(a.templates/('mask_%d.png' % i)).convert('L')
            alpha = np.asarray(alpha_image) / 255.
            templates.append(torch.from_numpy(rgb*alpha[:, :, None]).float().permute(2, 0, 1))
            alphas.append(torch.from_numpy(alpha).float()[None])
            template_boxes.append(alpha_image.getbbox())
        crop = CropResizePad(224)
        b = torch.tensor(np.asarray(template_boxes))
        templates = crop(torch.stack(templates), b).cuda()
        alphas = crop(torch.stack(alphas), b).cuda()
        model.ref_data = {
            'descriptors': model.descriptor_model.compute_features(templates, 'x_norm_clstoken')[None],
            'appe_descriptors': model.descriptor_model.compute_masked_patch_feature(templates, alphas[:, 0])[None]}
        # These are exactly SAM-6D's semantic and appearance operations. Do not
        # call its metric geometric projection or PEM until scaling is resolved.
        idx, objects, semantic, views = model.compute_semantic_score(query_cls)
        if len(idx) == 0:
            raise ValueError('No scene proposal matches the generated model templates.')
        appearance, _ = model.compute_appearance_score(views, objects, query_patch[idx])
        reference_features = []
        for path in a.references:
            rgba = Image.open(path).convert('RGBA')
            alpha = np.asarray(rgba.getchannel('A')) > 127
            if alpha.sum() < 64:
                continue
            y, x = np.nonzero(alpha)
            ref = Detections({'masks': torch.tensor(alpha[None], device='cuda').float(),
                              'boxes': torch.tensor([[x.min(), y.min(), x.max()+1, y.max()+1]], device='cuda')})
            reference_features.append(model.descriptor_model.forward_cls_token(np.asarray(rgba.convert('RGB')).copy(), ref))
        if not reference_features:
            raise ValueError('No usable target reference foreground for matching.')
        reference_features = F.normalize(torch.cat(reference_features), dim=-1)
        reference_scores = (F.normalize(query_cls[idx], dim=-1) @ reference_features.T).max(dim=1).values
        scores = 0.35*semantic + 0.25*appearance + 0.40*reference_scores
        records = []
        order = torch.argsort(scores, descending=True).cpu().tolist()
        all_records = []
        selected_masks = []
        for rank in order:
            index = int(idx[rank])
            mask = masks[index]
            duplicate = any((mask & other).sum()/max(1, (mask | other).sum()) > 0.65 for other in selected_masks)
            record = {'proposal_index': index, 'match_score': float(scores[rank]),
                      'semantic_score': float(semantic[rank]), 'appearance_score': float(appearance[rank]),
                      'reference_score': float(reference_scores[rank]), 'bbox_xyxy': boxes[index].tolist(),
                      'area': int(mask.sum()), 'duplicate': bool(duplicate)}
            all_records.append(record)
            if duplicate or len(records) >= 5 or record['match_score'] < 0.35:
                continue
            record = dict(record, mask='candidate_%02d.png' % len(records))
            Image.fromarray(mask.astype(np.uint8)*255).save(a.output/record['mask'])
            records.append(record)
            selected_masks.append(mask)
        manifest = {'method': 'SAM6D_SAM_DINOv2_semantic_appearance_reference',
                    'metric_geometry_used': False, 'manual_box_used': False, 'external_scene_mask_used': False,
                    'proposal_count': len(masks), 'candidates': records, 'all_ranked_proposals': all_records}
        write_json(a.output/'candidates.json', manifest)
        preview = Image.fromarray(image.copy())
        draw = ImageDraw.Draw(preview)
        for i, record in enumerate(records):
            draw.rectangle(record['bbox_xyxy'], outline='lime', width=3)
            draw.text(record['bbox_xyxy'][:2], '%d %.3f' % (i, record['match_score']), fill='black')
        preview.save(a.output/'candidates_overlay.png')
        if not records:
            raise ValueError('Automatic matching found no sufficiently similar target; inspect candidates.json.')
        print('AUTO TARGET: %d SAM proposals, %d ranked candidates; no manual prompts' % (len(masks), len(records)), flush=True)
