"""Offline threshold calibration on consented validation/test pairs; never retains images.

CSV fields: split (validation/test), left, right (local paths), same (1/0).
Prepare disjoint people/capture sessions in the two splits outside this tool.
"""
import argparse
import base64
import csv
import json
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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path);p.add_argument('--detector',required=True);p.add_argument('--recognizer',required=True)
    p.add_argument('--target-fmr',type=float,required=True)
    a=p.parse_args()
    if not 0<=a.target_fmr<1:p.error('Target FMR must be in [0,1).')
    # Temporary key; no face templates are stored during evaluation.
    f=FaceEngine(a.detector,a.recognizer,Fernet.generate_key(),0.0)
    splits={'validation':[],'test':[]};rejected={'validation':0,'test':0}
    with a.manifest.open(newline='',encoding='utf-8') as source:
        for row in csv.DictReader(source):
            split=row['split'];same=row['same']
            if split not in splits or same not in ('0','1'):p.error('Invalid split or same value.')
            try:
                images=[base64.b64encode((a.manifest.parent/row[key]).read_bytes()).decode() for key in ('left','right')]
                left,right=map(f.embedding,images)
                splits[split].append((float(left@right),same=='1'))
            except (OSError,FaceError):
                rejected[split]+=1
    threshold=calibrate(splits['validation'],a.target_fmr)
    print(json.dumps({'threshold':threshold,'validation':evaluate(splits['validation'],threshold),'test':evaluate(splits['test'],threshold),'quality_rejected_pairs':rejected,'warning':'Empirical conditional-on-quality metrics only; no PAD, subgroup, or deployment certification. Small samples are not reliable.'},indent=2))


if __name__=='__main__':main()
