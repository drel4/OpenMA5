"""Fetch pinned official Google packages for the standalone Android build."""
import argparse
import hashlib
from pathlib import Path
import shutil
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

BASE='https://dl.google.com/android/repository/'
PACKAGES=[('platforms;android-35','platforms/android-35','platform-35_r02.zip'),
          ('build-tools;35.0.0','build-tools/35.0.0','build-tools_r35_windows.zip'),
          ('ndk;25.2.9519653','ndk/25.2.9519653','android-ndk-r25c-windows.zip')]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--sdk',type=Path,required=True)
    args=parser.parse_args();sdk=args.sdk.resolve();sdk.mkdir(parents=True,exist_ok=True)
    cache=sdk/'downloads';cache.mkdir(exist_ok=True)
    with urllib.request.urlopen(BASE+'repository2-1.xml',timeout=60) as r:root=ET.fromstring(r.read())
    for package,relative,url in PACKAGES:
        dest=sdk/relative
        if (dest/'source.properties').exists():print('Installed:',dest,flush=True);continue
        matches=[a.find('complete') for p in root.findall('remotePackage') if p.attrib.get('path')==package
                 for a in p.findall('./archives/archive') if a.findtext('complete/url')==url]
        if not matches:raise RuntimeError('Pinned package unavailable: '+package)
        expected=matches[0].findtext('checksum');size=int(matches[0].findtext('size'))
        archive=cache/url
        if not archive.exists() or archive.stat().st_size!=size:
            print('Downloading',url,'(%d MiB)'%(size//1048576),flush=True)
            with urllib.request.urlopen(BASE+url,timeout=120) as r,archive.open('wb') as f:shutil.copyfileobj(r,f,1048576)
        digest=hashlib.sha1()
        with archive.open('rb') as f:
            for block in iter(lambda:f.read(1048576),b''):digest.update(block)
        if digest.hexdigest()!=expected:raise RuntimeError('Checksum mismatch: '+str(archive))
        staging=sdk/('extract-'+package.replace(';','-'))
        staging.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if not (staging/name).resolve().is_relative_to(staging.resolve()):raise RuntimeError('Unsafe archive path')
            z.extractall(staging)
        children=[p for p in staging.iterdir() if p.is_dir()]
        if len(children)!=1:raise RuntimeError('Unexpected archive layout: '+url)
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(children[0]),str(dest));staging.rmdir()
        print('Installed:',dest,flush=True)
    print('SDK ready:',sdk,flush=True)
if __name__=='__main__':main()
