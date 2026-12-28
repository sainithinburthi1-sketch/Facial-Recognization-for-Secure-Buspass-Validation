"""Local-only webcam experiment. No image or template is saved.
Use only with informed participants and permission for each presentation.
"""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import secrets

from cryptography.fernet import Fernet
from face_engine import FaceEngine, FaceError
from setup_face_models import provision

KINDS = ('Genuine', 'Different person', 'Printed photo', 'Screen photo', 'Video replay')


def measure(engine, reference, frames, direction):
    if len(frames)!=2 or direction not in (-1,1):
        raise ValueError('Expected two captures and a direction.')
    if frames[0]==frames[1]:
        return 'motion_failed'
    first, second = (engine.observation(frame) for frame in frames)
    # x is the relative nose position between the eyes, in unmirrored coordinates.
    if abs(first[1])>0.18 or (second[1]-first[1])*direction<0.12:
        return 'motion_failed'
    if float(first[0]@second[0]) < engine.threshold:
        return 'inconsistent'
    return 'accepted' if all(engine.compare_vector(v,reference,engine.model_id)['match']
                             for v,_ in (first,second)) else 'mismatch'


def summary(counts):
    result={}
    for kind in KINDS:
        row=counts.get(kind,Counter())
        n=sum(row.values())
        result[kind]={'attempts':n,'outcomes':dict(row),
                      'accepted_fraction':row.get('accepted',0)/n if n else None}
    return result


def run(engine, camera):
    from tkinter import Tk, Button, Label, StringVar, OptionMenu, messagebox
    from PIL import Image, ImageTk
    import cv2
    import time
    root=Tk()
    root.title('Bus pass · local camera lab')
    root.withdraw()
    if not messagebox.askyesno('Consent required','Do all participants consent to this local test, including use of any printed or recorded material? No photos are saved.'):
        root.destroy()
        return
    cap=cv2.VideoCapture(camera)
    if not cap.isOpened():
        cap.release()
        root.destroy()
        raise SystemExit('Camera unavailable. Check permissions or choose --camera 1.')
    root.deiconify()
    preview=Label(root)
    preview.pack()
    note=StringVar(value='Enroll one volunteer. Capture three clear views with small changes of pose.')
    Label(root,textvariable=note,wraplength=540).pack(pady=8)
    kind=StringVar(value=KINDS[0])
    menu=OptionMenu(root,kind,*KINDS)
    menu.pack()
    counts={k:Counter() for k in KINDS}
    samples=[]
    template=None
    start=None
    direction=None
    deadline=0
    frame=None
    captured_at=0

    def tick():
        nonlocal frame,captured_at
        ok,image=cap.read()
        if ok:
            frame=image
            captured_at=time.monotonic()
            pic=Image.fromarray(cv2.cvtColor(cv2.flip(image,1),cv2.COLOR_BGR2RGB))
            pic.thumbnail((640,480))
            preview.image=ImageTk.PhotoImage(pic)
            preview.configure(image=preview.image)
        else:
            frame=None
            note.set('Camera unavailable. Check the connection.')
        root.after(50,tick)

    def reset():
        nonlocal start
        start=None
        menu.configure(state='normal')
        button.configure(text='Capture centered face' if template else 'Capture enrollment sample')

    def new_subject():
        nonlocal template,frame
        frame=None
        template=None
        samples.clear()
        reset()
        note.set('Previous reference cleared. Enroll a consenting volunteer.')

    def capture():
        nonlocal start,template,direction,deadline
        if frame is None or time.monotonic()-captured_at>1:
            note.set('Wait for a fresh camera frame.')
            return
        ok,buf=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,85])
        if not ok:
            note.set('Camera encoding failed.')
            return
        encoded=base64.b64encode(buf).decode()
        try:
            if template is None:
                engine.embedding(encoded)
                if encoded in samples:
                    note.set('Capture a fresh sample with a slight pose change.')
                    return
                samples.append(encoded)
                if len(samples)<3:
                    note.set(f'{len(samples)}/3 captured. Change pose slightly.')
                    return
                template=engine.enroll(samples)
                samples.clear()
                reset()
                note.set('Reference ready. Choose a trial type and face the camera straight on.')
                return
            if start is None:
                start=encoded
                direction=secrets.choice((-1,1))
                deadline=time.monotonic()+8
                menu.configure(state='disabled')
                button.configure(text='Capture turned face')
                note.set('Turn your nose toward the '+('LEFT' if direction==1 else 'RIGHT')+' side of the mirrored preview. Capture within 8 seconds.')
                return
            outcome='timeout' if time.monotonic()>deadline else measure(engine,template,[start,encoded],direction)
        except FaceError as exc:
            if template is None:
                samples.clear()
                note.set(str(exc)+' Restart enrollment.')
                return
            outcome='quality_rejected'
        counts[kind.get()][outcome]+=1
        note.set(f'{kind.get()} · {outcome}. Return to center for the next trial. This is experimental.')
        reset()

    def report():
        print(json.dumps(dict(model_id=engine.model_id,threshold=engine.threshold,
              trials=summary(counts),warning='Experimental motion and similarity only. No liveness certification.'),indent=2),flush=True)
        messagebox.showinfo('Session results','\n'.join(f"{k}: {v['accepted']} accepted of {sum(v.values())}" for k,v in counts.items())+'\nDetails printed in terminal. No files saved.')

    button=Button(root,text='Capture enrollment sample',command=capture)
    button.pack(pady=5)
    Button(root,text='Discard reference and enroll again',command=new_subject).pack()
    Button(root,text='Show aggregate results',command=report).pack()
    Button(root,text='Close and clear session',command=root.destroy).pack(pady=6)
    try:
        tick()
        root.mainloop()
    finally:
        cap.release()
        samples.clear()
        frame=template=start=None


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--camera',type=int,default=0)
    parser.add_argument('--threshold',type=float,required=True,help='Experimental cosine threshold, never used by the staff app.')
    args=parser.parse_args()
    run(FaceEngine(*provision(Path('private_models')),Fernet.generate_key(),args.threshold),args.camera)
