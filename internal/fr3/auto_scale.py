"""Evaluate automatically matched SAM proposals against metric scene depth."""
from pathlib import Path
from .io import read_json, write_json, load_mask
from .scale import fit_depth


def fit_automatic(mesh, depth, K, folder, config):
    folder = Path(folder)
    manifest = read_json(folder/'candidates.json')
    attempts, eligible = [], []
    for index, candidate in enumerate(manifest['candidates']):
        mask_path = folder/candidate['mask']
        attempt = dict(candidate, index=index)
        try:
            mask = load_mask(mask_path, depth.shape)
            factor, report = fit_depth(mesh, depth, K, mask, config)
            attempt.update(scale_report=report, factor=factor)
            if report['accepted']:
                # Appearance identifies the intended object; geometric checks
                # reject shape-inconsistent/background matches before ranking.
                eligible.append((candidate['match_score'], factor, report, mask_path, mask))
        except ValueError as exc:
            attempt['error'] = str(exc)
        attempts.append(attempt)
        write_json(folder/'scale_candidates.json', {'attempts': attempts, 'accepted_count': len(eligible)})
        print('AUTO SCALE candidate %d/%d: %s' % (index+1, len(manifest['candidates']),
              'accepted' if attempt.get('scale_report', {}).get('accepted') else 'rejected'), flush=True)
    if not eligible:
        raise ValueError('Automatic target/scale checks rejected all candidates; inspect auto_target/scale_candidates.json. No pose was produced.')
    eligible.sort(key=lambda item: item[0], reverse=True)
    best = eligible[0]
    for other in eligible[1:]:
        overlap = (best[4] & other[4]).sum()/max(1, (best[4] | other[4]).sum())
        if best[0]-other[0] < 0.025 and overlap < 0.25:
            raise ValueError('Multiple distinct objects match the reference and pass depth checks with similar scores. Automatic target is ambiguous; no pose was produced.')
    score, factor, report, mask_path, _ = best
    report = dict(report, target_selection='automatic', target_match_score=score)
    write_json(folder/'selection.json', {'mask': mask_path.name, 'match_score': score,
        'scale_factor': factor, 'manual_input_used': False, 'accepted': True})
    return factor, report, mask_path
