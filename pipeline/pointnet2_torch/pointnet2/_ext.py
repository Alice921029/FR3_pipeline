"""Pure-PyTorch stand-in for SAM-6D PEM's compiled `pointnet2._ext` (Pointnet2_PyTorch CUDA ops).

Why: Windows application control (Smart App Control) now blocks the locally built, unsigned _ext.cp39-win_amd64.pyd
("DLL load failed ... application control policy has blocked this file"), so SAM-6D pose estimation cannot import it.
This module is put in front of site-packages through PYTHONPATH (v3_cad/run_v3.py); nothing in the system is changed.
Same semantics as the CUDA kernels (Pointnet2_PyTorch/pointnet2_ops _ext-src):
  furthest_point_sampling: start at index 0, keep the running min squared distance, take the first maximum
  ball_query: first `nsample` indices (index order) with d^2 < r^2; the first hit fills every slot; no hit -> 0
  three_nn: 3 nearest by squared distance, ascending
Index outputs are int32 like the kernels.
"""
import torch


def furthest_point_sampling(xyz, npoint):
    xyz = xyz.float()
    B, N, _ = xyz.shape
    dist = torch.full((B, N), 1e10, device=xyz.device)
    idx = torch.zeros(B, dtype=torch.long, device=xyz.device)
    ar = torch.arange(B, device=xyz.device)
    out = torch.empty(B, npoint, dtype=torch.long, device=xyz.device)
    for j in range(npoint):
        out[:, j] = idx
        if j == npoint - 1:
            break
        d = ((xyz - xyz[ar, idx][:, None, :]) ** 2).sum(-1)
        dist = torch.minimum(dist, d)
        idx = torch.argmax(dist, dim=1)
    return out.int()


def gather_points(features, idx):
    C = features.shape[1]
    return torch.gather(features, 2, idx.long()[:, None, :].expand(-1, C, -1))


def gather_points_grad(grad_out, idx, N):
    B, C, _ = grad_out.shape
    g = torch.zeros(B, C, N, dtype=grad_out.dtype, device=grad_out.device)
    return g.scatter_add_(2, idx.long()[:, None, :].expand(-1, C, -1), grad_out)


def three_nn(unknown, known):
    d2 = torch.cdist(unknown.float(), known.float()) ** 2
    d, i = torch.topk(d2, 3, dim=-1, largest=False, sorted=True)
    return d, i.int()


def three_interpolate(features, idx, weight):
    B, c, m = features.shape
    n = idx.shape[1]
    g = torch.gather(features[:, :, None, :].expand(-1, -1, n, -1), 3, idx.long()[:, None, :, :].expand(-1, c, -1, -1))
    return (g * weight[:, None, :, :]).sum(-1)


def three_interpolate_grad(grad_out, idx, weight, m):
    B, c, n = grad_out.shape
    g = torch.zeros(B, c, m, dtype=grad_out.dtype, device=grad_out.device)
    src = (grad_out[:, :, :, None] * weight[:, None, :, :]).reshape(B, c, n * 3)
    return g.scatter_add_(2, idx.long().reshape(B, 1, n * 3).expand(-1, c, -1), src)


def group_points(features, idx):
    B, C, N = features.shape
    _, npoint, nsample = idx.shape
    flat = idx.long().reshape(B, 1, npoint * nsample).expand(-1, C, -1)
    return torch.gather(features, 2, flat).reshape(B, C, npoint, nsample)


def group_points_grad(grad_out, idx, N):
    B, C, npoint, nsample = grad_out.shape
    g = torch.zeros(B, C, N, dtype=grad_out.dtype, device=grad_out.device)
    return g.scatter_add_(2, idx.long().reshape(B, 1, npoint * nsample).expand(-1, C, -1),
                          grad_out.reshape(B, C, npoint * nsample))


def ball_query(new_xyz, xyz, radius, nsample):
    B, npoint, _ = new_xyz.shape
    out = torch.zeros(B, npoint, nsample, dtype=torch.long, device=xyz.device)
    step = max(1, int(2e8 // max(1, xyz.shape[1] * B)))                    # bound the (B, chunk, N) distance matrix
    for s in range(0, npoint, step):
        q = new_xyz[:, s:s + step].float()
        d2 = ((q[:, :, None, :] - xyz.float()[:, None, :, :]) ** 2).sum(-1)
        hit = d2 < radius * radius
        rank = torch.cumsum(hit.int(), dim=-1) - 1
        take = hit & (rank < nsample)
        o = torch.zeros(B, q.shape[1], nsample, dtype=torch.long, device=xyz.device)
        b, p, k = torch.nonzero(take, as_tuple=True)
        o[b, p, rank[b, p, k].long()] = k
        cnt = hit.sum(-1).clamp(max=nsample)
        first = o[..., :1].expand(-1, -1, nsample)
        slot = torch.arange(nsample, device=xyz.device)[None, None, :]
        out[:, s:s + step] = torch.where(slot < cnt[..., None], o, first)
    return out.int()
