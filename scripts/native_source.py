"""Download fixed source archives; no Git history or example images required."""
import argparse
from pathlib import Path, PurePosixPath
import urllib.request
import zipfile
import json
import hashlib

TRELLIS_COMMIT='442aa1e1afb9014e80681d3bf604e8d728a86ee7'
FLEXICUBES_COMMIT='815e075a2a400d06c48d94c347674344ed6ae5c5'
DINO_COMMIT='7764ea0f912e53c92e82eb78a2a1631e92725fc8'

def fetch_source(repository,revision,dest,downloads,only_package=None):
    dest=Path(dest).resolve();downloads=Path(downloads);downloads.mkdir(parents=True,exist_ok=True)
    marker=dest/'.source_revision.json'
    if marker.is_file() and json.loads(marker.read_text(encoding='utf-8'))['revision']==revision:
        print('[source] Already prepared: '+repository,flush=True);return
    archive=downloads/(repository.replace('/','_')+'_'+revision+'.zip')
    if not archive.is_file():
        print('[source] Downloading '+repository+' '+revision,flush=True)
        temp=archive.with_suffix('.part')
        urllib.request.urlretrieve('https://codeload.github.com/'+repository+'/zip/'+revision,temp)
        temp.replace(archive)
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            parts=PurePosixPath(member.filename).parts[1:]
            if not parts or member.is_dir():continue
            if only_package and parts[0] not in [only_package,'LICENSE','LICENSE.txt','README.md','.gitmodules']:continue
            target=dest.joinpath(*parts).resolve()
            if not target.is_relative_to(dest):raise ValueError('Archive path outside destination')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(z.read(member))
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    marker.write_text(json.dumps({'repository':repository,'revision':revision,'archive_sha256':digest},indent=2),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--model-root',type=Path,required=True);a=p.parse_args()
    root=a.model_root.resolve();downloads=root/'downloads'
    fetch_source('microsoft/TRELLIS',TRELLIS_COMMIT,root/'TRELLIS',downloads,'trellis')
    fetch_source('MaxtirError/FlexiCubes',FLEXICUBES_COMMIT,
                 root/'TRELLIS/trellis/representations/mesh/flexicubes',downloads)
    fetch_source('facebookresearch/dinov2',DINO_COMMIT,
                 root/'cache/torch/hub/facebookresearch_dinov2_main',downloads)

if __name__=='__main__':main()
