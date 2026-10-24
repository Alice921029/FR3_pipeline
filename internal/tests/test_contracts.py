import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image
import trimesh

from fr3.io import load_query, load_mask, write_json
from fr3.scale import known_dimension, similarity, fit_depth
from fr3.results import decode_rle, pose_quality


def synthetic_box():
    """Analytic ray/slab RGB-D of an oblique cuboid, independent of the scale fitter."""
    from scipy.spatial.transform import Rotation
    h, w = 180, 220
    K = np.array([[230., 0, w/2], [0, 230., h/2], [0, 0, 1]])
    R = Rotation.from_euler('xyz', [22, 31, -12], degrees=True).as_matrix()
    translation = np.array([4., -3., 380.])
    extents = np.array([1., 0.65, 0.45])
    true_scale = 85.
    yy, xx = np.indices((h, w))
    rays = np.stack([(xx-K[0,2])/K[0,0], (yy-K[1,2])/K[1,1], np.ones((h,w))], axis=-1)
    origin = -translation @ R
    directions = rays @ R
    t1 = (-extents*true_scale/2 - origin) / directions
    t2 = (extents*true_scale/2 - origin) / directions
    near = np.minimum(t1,t2).max(axis=-1)
    far = np.maximum(t1,t2).min(axis=-1)
    mask = (near > 0) & (far >= near)
    depth = np.where(mask, near, 0)
    return trimesh.creation.box(extents), depth, K, mask, true_scale


class Contracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        Image.fromarray(np.zeros((48,64,3),dtype=np.uint8)).save(self.root/'rgb.png')
        Image.fromarray(np.full((48,64),750,dtype=np.uint16)).save(self.root/'depth.png')
        self.camera = {'cam_K':[60,0,32,0,60,24,0,0,1], 'depth_scale':1.}
        write_json(self.root/'camera.json',self.camera)
        self.query = {k:str(self.root/(k+'.png' if k!='camera' else 'camera.json')) for k in ('rgb','depth','camera')}

    def tearDown(self):
        self.tmp.cleanup()

    def test_depth_units(self):
        _, depth, _ = load_query(self.query)
        self.assertEqual(depth[0,0],750)
        self.camera['depth_scale'] = 0.1
        write_json(self.root/'camera.json',self.camera)
        self.assertEqual(load_query(self.query)[1][0,0],75)

    def test_reject_8bit_preview(self):
        Image.fromarray(np.full((48,64),75,dtype=np.uint8)).save(self.root/'depth.png')
        with self.assertRaisesRegex(ValueError,'16-bit'):
            load_query(self.query)

    def test_reject_wrong_registration_shape(self):
        Image.fromarray(np.full((24,32),750,dtype=np.uint16)).save(self.root/'depth.png')
        with self.assertRaisesRegex(ValueError,'registered'):
            load_query(self.query)

    def test_reject_nonfinite_depth_and_invalid_camera(self):
        np.save(self.root/'bad.npy',np.full((48,64),np.nan))
        self.query['depth']=str(self.root/'bad.npy')
        with self.assertRaisesRegex(ValueError,'nonfinite'):
            load_query(self.query)
        self.camera['cam_K'][0] = -1
        write_json(self.root/'camera.json',self.camera)
        with self.assertRaisesRegex(ValueError,'cam_K'):
            load_query(self.query)

    def test_mask_requires_isolated_target(self):
        Image.fromarray(np.ones((48,64),dtype=np.uint8)*255).save(self.root/'mask.png')
        with self.assertRaises(ValueError):
            load_mask(self.root/'mask.png',(48,64))

    def test_dimension_scale_preserves_proportions(self):
        mesh=trimesh.creation.box([1,2,3])
        factor, report=known_dimension(mesh,{'size_mm':120,'axis':'longest'})
        np.testing.assert_allclose(mesh.extents*factor,[40,80,120])
        self.assertEqual(report['quality'],'dimension_constrained')
        for value in (0,-2,float('nan')):
            with self.assertRaises(ValueError):
                known_dimension(mesh,{'size_mm':value})

    def test_similarity_recovers_uniform_scale_and_proper_rotation(self):
        from scipy.spatial.transform import Rotation
        X=np.random.RandomState(4).randn(200,3)
        R=Rotation.from_euler('xyz',[17,-23,41],degrees=True).as_matrix()
        Y=37*X@R.T+np.array([6,3,400])
        s,r,t=similarity(X,Y)
        self.assertAlmostEqual(s,37)
        np.testing.assert_allclose(r,R,atol=1e-10)
        np.testing.assert_allclose(t,[6,3,400],atol=1e-10)

    def test_depth_fit_recovers_scale_from_partial_visible_box(self):
        mesh,depth,K,mask,expected=synthetic_box()
        factor,report=fit_depth(mesh,depth,K,mask,{})
        self.assertTrue(report['accepted'], report)
        self.assertLess(abs(factor-expected)/expected,0.10)

    def test_depth_fit_rejects_missing_target_depth(self):
        mesh,depth,K,mask,_=synthetic_box()
        with self.assertRaisesRegex(ValueError,'Insufficient'):
            fit_depth(mesh,depth*0,K,mask,{})

    def test_decode_rle_preserves_column_major_pixel_locations(self):
        expected=np.array([[False,True,False],[False,True,True]])
        mask=decode_rle({'size':[2,3],'counts':[2,2,1,1]})
        np.testing.assert_array_equal(mask,expected)
        with self.assertRaises(ValueError):
            decode_rle({'size':[2,3],'counts':[7]})

    def test_pose_validation_rejects_background_offset(self):
        from scipy.spatial.transform import Rotation
        mesh,depth,K,mask,scale=synthetic_box()
        mesh.apply_scale(scale)
        np.random.seed(42)
        points,ids=mesh.sample(35000,return_index=True)
        normals=np.asarray(mesh.face_normals)[ids]
        R=Rotation.from_euler('xyz',[22,31,-12],degrees=True).as_matrix()
        correct={'R':R.tolist(),'t':[4,-3,380]}
        good=pose_quality(correct,mesh,points,normals,depth,K,mask)
        self.assertTrue(good['accepted'],good)
        incorrect={'R':R.tolist(),'t':[150,-60,500]}
        self.assertFalse(pose_quality(incorrect,mesh,points,normals,depth,K,mask)['accepted'])


if __name__=='__main__':
    unittest.main()
