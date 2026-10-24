"""Download the fixed mesh checkpoints using stdlib; verify remote LFS SHA256."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.request
from setup_common import sha256,save_json,REVISION,ENCODER_HASH

def json_url(url):
    with urllib.request.urlopen(url,timeout=60) as response:return json.load(response)

def download_verified(url,dest,expected=None,git_blob=None):
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    valid=dest.is_file()
    if valid and expected:valid=sha256(dest)==expected
    if valid and git_blob:
        data=dest.read_bytes()
        valid=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==git_blob
    if valid:
        print('[cache] Present: '+dest.name,flush=True);return dest
    partial=dest.with_suffix(dest.suffix+'.part')
    for attempt in range(4):
        try:
            offset=partial.stat().st_size if partial.exists() else 0
            request=urllib.request.Request(url,headers={'Range':'bytes='+str(offset)+'-'} if offset else {})
            with urllib.request.urlopen(request,timeout=60) as response:
                append=offset>0 and response.status==206
                if not append:offset=0
                total=offset;next_progress=((total//(256*1024*1024))+1)*256*1024*1024
                with partial.open('ab' if append else 'wb') as stream:
                    while chunk:=response.read(4*1024*1024):
                        stream.write(chunk);total+=len(chunk)
                        if total>=next_progress:
                            print('[cache] '+dest.name+': '+str(total//(1024*1024))+' MiB',flush=True)
                            next_progress+=256*1024*1024
            digest=sha256(partial)
            if expected and digest!=expected:raise ValueError('SHA256 mismatch: '+dest.name)
            if git_blob:
                data=partial.read_bytes()
                actual=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
                if actual!=git_blob:raise ValueError('Git blob hash mismatch: '+dest.name)
            partial.replace(dest)
            print('[cache] Verified: '+dest.name,flush=True);return dest
        except Exception:
            if attempt==3:raise
            time.sleep(2)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--model-root',required=True,type=Path);a=p.parse_args()
    root=a.model_root.resolve()
    repository='microsoft/TRELLIS-image-large'
    info=json_url('https://huggingface.co/api/models/'+repository+'/revision/'+REVISION+'?blobs=true')
    if info['sha']!=REVISION:raise ValueError('Unexpected checkpoint revision')
    metadata={x['rfilename']:x for x in info['siblings']}
    snapshot=root/'cache/huggingface/mesh-snapshot'/REVISION
    base='https://huggingface.co/'+repository+'/resolve/'+REVISION+'/'
    download_verified(base+'pipeline.json?download=true',snapshot/'pipeline.json',git_blob=metadata['pipeline.json']['blobId'])
    config=json.loads((snapshot/'pipeline.json').read_text(encoding='utf-8'))['args']
    files=['pipeline.json']
    for name in ['sparse_structure_decoder','sparse_structure_flow_model','slat_decoder_mesh','slat_flow_model']:
        prefix=config['models'][name];files.extend([prefix+'.json',prefix+'.safetensors'])
    jobs=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for file in files[1:]:
            item=metadata[file];lfs=item.get('lfs')
            if file.endswith('.safetensors') and not lfs:raise ValueError('Missing upstream LFS hash: '+file)
            jobs.append(pool.submit(download_verified,base+file+'?download=true',snapshot/file,
                                    lfs['sha256'] if lfs else None,None if lfs else item['blobId']))
        encoder=root/'cache/torch/hub/checkpoints/dinov2_vitl14_reg4_pretrain.pth'
        jobs.append(pool.submit(download_verified,
            'https://dl.fbaipublicfiles.com/dinov2/dinov2_vitl14/dinov2_vitl14_reg4_pretrain.pth',encoder,ENCODER_HASH))
        for job in jobs:job.result()
    records=[{'file':file,'sha256':sha256(snapshot/file)} for file in files]
    save_json(root/'trellis_weights.json',{'revision':REVISION,'snapshot':str(snapshot),'files':records,
              'download_verification':'Hugging Face upstream LFS SHA256; JSON Git blob SHA1; fixed DINO SHA256'})
    print('[cache] All weights verified and ready for offline inference',flush=True)

if __name__=='__main__':main()
