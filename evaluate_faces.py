"""Offline threshold calibration on consented validation/test pairs; never retains images.

CSV fields: split, left, right, same, left_subject, right_subject.
Use pseudonymous subject IDs and distinct real captures, with explicit consent.
"""
import argparse
import base64
import csv
import json
import hashlib
from pathlib import Path
from cryptography.fernet import Fernet
from face_engine import FaceEngine,FaceError


def evaluate(rows,threshold):
    genuine=[score for score,same in rows if same]
    impostor=[score for score,same in rows if not same]
    if not genuine or not impostor:
        raise ValueError('Each split needs genuine and impostor pairs.')
    return {'genuine_pairs':len(genuine),'impostor_pairs':len(impostor),
            'false_nonmatch_rate':sum(s<threshold for s in genuine)/len(genuine),
            'false_match_rate':sum(s>=threshold for s in impostor)/len(impostor)}


def calibrate(rows,target):
    # Use only the validation split for selecting a threshold.
    feasible=[]
    for i in range(-999,1000):
        threshold=i/1000
        m=evaluate(rows,threshold)
        if m['false_match_rate']<=target:
            feasible.append((m['false_nonmatch_rate'],threshold))
    if not feasible:
        raise ValueError('No threshold meets the requested empirical false-match target.')
    return min(feasible)[1]


def read_pairs(manifest):
    # Reject mislabeled pairs, split leakage and duplicate captures before inference.
    # Identity labels/capture consent remain the curator's responsibility.
    people={}; images={}; pairs=set()
    with manifest.open(newline='',encoding='utf-8') as source:
        for row in csv.DictReader(source):
            split=row['split']; same=row['same']
            a=row['left_subject'].strip(); b=row['right_subject'].strip()
            if split not in ('validation','test') or same not in ('0','1') or not a or not b or (a==b)!=(same=='1'):
                raise ValueError('Invalid split, subject ID or pair label.')
            paths=[(manifest.parent/row[k]).resolve() for k in ('left','right')]
            hashes=[]
            for subject,path in zip((a,b),paths):
                if people.setdefault(subject,split)!=split:
                    raise ValueError('Subject leakage across validation and test.')
                if not path.is_file() or path.stat().st_size>1_500_000:
                    raise ValueError('Manifest has a missing or oversized image.')
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                if images.setdefault(digest,(subject,split))!=(subject,split):
                    raise ValueError('Image reused under different subjects or splits.')
                hashes.append(digest)
            key=tuple(sorted(hashes))
            if hashes[0]==hashes[1] or key in pairs:
                raise ValueError('Identical capture or duplicate pair.')
            pairs.add(key)
            yield split,same=='1',paths


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path);p.add_argument('--detector',required=True);p.add_argument('--recognizer',required=True)
    p.add_argument('--target-fmr',type=float,required=True)
    a=p.parse_args()
    if not 0<=a.target_fmr<1:p.error('Target FMR must be in [0,1).')
    # Temporary key; no face templates are stored during evaluation.
    f=FaceEngine(a.detector,a.recognizer,Fernet.generate_key(),0.0)
    splits={'validation':[],'test':[]};rejected={'validation':0,'test':0}
    # Materialize/validate manifest before processing any face images.
    for split,same,paths in list(read_pairs(a.manifest)):
        try:
            images=[base64.b64encode(path.read_bytes()).decode() for path in paths]
            left,right=map(f.embedding,images)
            splits[split].append((float(left@right),same))
        except FaceError:
            rejected[split]+=1
    threshold=calibrate(splits['validation'],a.target_fmr)
    print(json.dumps({'threshold':threshold,'validation':evaluate(splits['validation'],threshold),'test':evaluate(splits['test'],threshold),'quality_rejected_pairs':rejected,'model_id':f.model_id,'warning':'Empirical conditional-on-quality metrics only; no PAD, subgroup, or deployment certification. Small samples are not reliable.'},indent=2))


if __name__=='__main__':main()
