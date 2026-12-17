"""Generate the Humpback logo assets (SVG, PNG, ICO) from one definition.

The mark: a humpback's broad front flipper, knobs along its leading edge and a
highlight stroke, rising out of three brush-stroke waves. The outlines carry a
little deterministic wobble so the mark reads as drawn rather than constructed.
The wordmark is "humpback" in Faculty Glyphic (OFL, bundled in fonts/),
converted to outlines.

The wave and fin settings below were tuned in the design playground.

Run from the repo root:  python3 branding/humpback/generate.py
Needs: skia-pathops, uharfbuzz, fonttools (pip), Pillow, and rsvg-convert
(librsvg) for the PNG exports. Without rsvg-convert only the SVGs are written.
"""

import math
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

import pathops
import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

# ---------- fin geometry ----------
def cub(p0,p1,p2,p3,t): return tuple((1-t)**3*a+3*(1-t)**2*t*b+3*(1-t)*t*t*c+t**3*d for a,b,c,d in zip(p0,p1,p2,p3))
def fin_noise(seed, n=3, base=1.0):
    r=random.Random(seed); comps=[(r.uniform(0.8,2.2)*(k+1)**0.7, r.uniform(0,6.28), base/(k+1)**1.3) for k in range(n)]
    return lambda u: sum(a*math.sin(fr*u*2*math.pi+ph) for fr,ph,a in comps)
def flipper(spine=((80,204),(84,130),(116,74),(162,24)), w0=50, tipw=0.45, nb=5, amp=4.5, s0=0.1, s1=0.93,
            skew=0.3, flat=0.6, wob=0.9, seed=3, n=320, belly=0.0):
    nl=fin_noise(seed,base=wob); nt=fin_noise(seed+7,base=wob*0.8)
    L=[];T=[]
    for i in range(n+1):
        s=i/n
        p=cub(*spine,s); q=cub(*spine,min(1,s+1e-3)); r=cub(*spine,max(0,s-1e-3))
        dx,dy=q[0]-r[0],q[1]-r[1]; ln=math.hypot(dx,dy); nx,ny=-dy/ln,dx/ln
        if nx>0: nx,ny=-nx,-ny
        w=w0*(1-tipw*s)*((1-s)**0.32)*(1+belly*math.sin(math.pi*s))
        b=0
        if s0<s<s1:
            u=(s-s0)/(s1-s0)*nb; k=min(nb-1,int(u)); t=u-k; c=0.5+skew*0.5
            prof=math.sin(math.pi/2*t/c) if t<c else math.cos(math.pi/2*(t-c)/(1-c))**flat
            b=amp*(1-0.35*k/max(1,nb-1))*prof*(0.85+0.3*random.Random(seed+k).random())
        fade=min(1,(1-s)*8)
        L.append((p[0]+nx*(w*0.5+b+nl(s)*fade),p[1]+ny*(w*0.5+b+nl(s)*fade)))
        T.append((p[0]-nx*(w*0.5+nt(s)*fade),p[1]-ny*(w*0.5+nt(s)*fade)))
    return L+list(reversed(T))

OUT=str(Path(__file__).parent); os.makedirs(OUT+'/svg',exist_ok=True); os.makedirs(OUT+'/png',exist_ok=True)
f=lambda v:('%.2f'%v).rstrip('0').rstrip('.')
def to(pts):
    p=pathops.Path(); p.moveTo(*pts[0]); [p.lineTo(*q) for q in pts[1:]]; p.close(); return p
def d(p):
    pen=SVGPathPen(None); p.draw(pen); return re.sub(r'-?\d+\.\d+',lambda m:f(float(m.group())),pen.getCommands())
def xf(p,a,b,c,dd,e,ff):
    q=pathops.Path(); p.draw(TransformPen(q.getPen(),(a,b,c,dd,e,ff))); return q

# ---------- settings from the Logo playground ----------
FIN_Y=1
WAVES=[  # left,right,y,swell,swells,thick,phase,wobble,colour,seed,taperL,taperR
 (1,164,180,1.9,3.05,8.9,4.38,0.7,'#4FD1C5',13,0.6,0.9),
 (18,123,194.5,2.1,1.5,5.9,1.28,0.5,'#278681',23,1.2,0.5),
 (26,127,208,2.8,1.9,6.1,0.66,0.7,'#1C5F62',31,0.7,1.1)]
CORAL='#FF7A5C'; HL='#FFB49F'; NAVY='#0B1C2C'; FOAM='#EAF4F4'; WHITE='#FFFFFF'

# ---------- waves: same maths as the playground ----------
def rnd(s,k): x=math.sin(s*12.9898+k*78.233)*43758.5453; return x-math.floor(x)
def noise(seed,base):
    c=[((0.8+1.4*rnd(seed,k*3+1))*(k+1)**0.7, 6.28*rnd(seed,k*3+2), base/(k+1)**1.3) for k in range(3)]
    return lambda u: sum(a*math.sin(fr*u*2*math.pi+ph) for fr,ph,a in c)
def wave(x0,x1,y,amp,cyc,th,ph,wob,col,seed,tl,tr,n=100):
    x1=max(x0+4,x1); pr=noise(seed,0.22); cn=noise(seed+3,wob); top=[];bot=[]
    for k in range(n+1):
        t=k/n; x=x0+(x1-x0)*t
        env=min(1,t/0.5)**tl if t<0.5 else min(1,(1-t)/0.5)**tr
        env=math.sin(math.pi/2*env); yy=y-amp*math.sin(2*math.pi*cyc*t+ph)+cn(t); h=th*env*(1+pr(t))
        top.append((x,yy-h*0.45)); bot.append((x,yy+h*0.55))
    return top,bot
W=[wave(*w) for w in WAVES]
wpaths=[to(t+list(reversed(b))) for t,b in W]
wcols=[w[8] for w in WAVES]
mid=[(p[0],(p[1]+q[1])/2) for p,q in zip(*W[0])]
above=to([(-400,-400),(600,-400),(600,mid[-1][1])]+list(reversed(mid))+[(-400,mid[0][1])])

# ---------- fin (as in the file pack) moved by FIN_Y, cut by the front wave ----------
SP=((76,206),(78,128),(118,70),(166,28)); W0=54
pts=flipper(w0=W0,amp=5,nb=5,wob=0.9,seed=9,skew=0.4,s1=0.84,spine=SP,n=260)
ext=to([pts[0],(pts[0][0]-2,262),(pts[-1][0]+2,262),pts[-1]])
fin=pathops.op(to(pts),ext,pathops.PathOp.UNION)
a_=[];b_=[]
for k in range(41):
    s=0.25+0.55*k/40; p=cub(*SP,s); q=cub(*SP,s+1e-3); dx,dy=q[0]-p[0],q[1]-p[1]; ln=math.hypot(dx,dy); nx,ny=-dy/ln,dx/ln
    if nx>0: nx,ny=-nx,-ny
    off=-W0*(1-0.45*s)*((1-s)**0.32)*0.22; th=2.2*math.sin(math.pi*k/40)
    a_.append((p[0]+nx*(off+th),p[1]+ny*(off+th))); b_.append((p[0]+nx*(off-th*0.4),p[1]+ny*(off-th*0.4)))
hl=to(a_+list(reversed(b_)))
fin=xf(fin,1,0,0,1,0,FIN_Y); hl=xf(hl,1,0,0,1,0,FIN_Y)
fin=pathops.op(fin,above,pathops.PathOp.INTERSECTION)
hl=pathops.op(hl,fin,pathops.PathOp.INTERSECTION)
fin_knock=pathops.op(fin,hl,pathops.PathOp.DIFFERENCE)
# one-colour mark: everything merged into one shape
mono=fin_knock
for w in wpaths: mono=pathops.op(mono,w,pathops.PathOp.UNION)

bounds=[fin.bounds]+[w.bounds for w in wpaths]
MX0=min(b[0] for b in bounds); MY0=min(b[1] for b in bounds); MX1=max(b[2] for b in bounds); MY1=max(b[3] for b in bounds)
MW=MX1-MX0; MH=MY1-MY0; MCX=(MX0+MX1)/2; MCY=(MY0+MY1)/2

def mark(colour=True, fc=CORAL, single=None):
    if single: return f'<path fill="{single}" d="{d(mono)}"/>'
    s=''.join(f'<path fill="{c}" d="{d(w)}"/>' for w,c in reversed(list(zip(wpaths,wcols))))
    return f'<path fill="{fc}" d="{d(fin)}"/><path fill="{HL}" d="{d(hl)}"/>'+s
def svg(vb,body,title='Humpback'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(f(v) for v in vb)}" role="img" aria-labelledby="t"><title id="t">{title}</title>{body}</svg>\n'

files={}
vb=(MX0,MY0,MW,MH)
files['humpback-mark.svg']=svg(vb,mark())
files['humpback-mark-navy.svg']=svg(vb,mark(single=NAVY))
files['humpback-mark-white.svg']=svg(vb,mark(single=WHITE))
files['humpback-mark-coral.svg']=svg(vb,mark(single=CORAL))
# the fin alone, for small one-colour places such as the desktop app's Mac menu bar icon
fb=fin_knock.bounds
files['humpback-fin-white.svg']=svg((fb[0],fb[1],fb[2]-fb[0],fb[3]-fb[1]),f'<path fill="{WHITE}" d="{d(fin_knock)}"/>')
def icon(bg,body,radius,size=1024,fill=0.64):
    k=size*fill/max(MW,MH); tx=size/2-MCX*k; ty=size/2-MCY*k
    return svg((0,0,size,size),f'<rect width="{size}" height="{size}" rx="{radius}" fill="{bg}"/><g transform="translate({f(tx)} {f(ty)}) scale({f(k)})">{body}</g>')
files['humpback-app-icon.svg']=icon(NAVY,mark(),0)
files['humpback-app-icon-rounded.svg']=icon(NAVY,mark(),230)
files['humpback-app-icon-light.svg']=icon(WHITE,mark(single=NAVY),0)
files['favicon.svg']=icon(NAVY,mark(),7,32,0.82)

# ---------- wordmark: Faculty Glyphic, as the browser drew it in the playground ----------
FONT=OUT+'/fonts/FacultyGlyphic-Regular.ttf'; font=TTFont(FONT); upm=font['head'].unitsPerEm
gs=font.getGlyphSet(); order=font.getGlyphOrder()
face=hb.Face(hb.Blob.from_file_path(FONT)); hf=hb.Font(face)
buf=hb.Buffer(); buf.add_str('humpback'); buf.guess_segment_properties(); hb.shape(hf,buf,{'kern':True,'liga':True})
SIZE=72; TRACK=0.005*SIZE; PX=SIZE/upm
word=pathops.Path(); x=0
for info,pos in zip(buf.glyph_infos,buf.glyph_positions):
    rp=DecomposingRecordingPen(gs); gs[order[info.codepoint]].draw(rp)
    g=pathops.Path(); rp.replay(TransformPen(g.getPen(),(PX,0,0,-PX,x+pos.x_offset*PX,-pos.y_offset*PX)))
    word=pathops.op(word,g,pathops.PathOp.UNION); x+=pos.x_advance*PX+TRACK
# the playground asked for weight 600 of a one-weight font, so browsers drew it slightly emboldened: match that
word_light=xf(word,1,0,0,1,0,0)  # plain weight, used for light text on dark backgrounds
emb=xf(word,1,0,0,1,0,0)
emb.stroke(SIZE/32, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4); emb.convertConicsToQuads()
word=pathops.op(word,emb,pathops.PathOp.UNION)
# lockup geometry from the playground: 150 px mark box (viewBox -15 0 230 230), text 114 px from its left,
# line box centred on the mark box
k=150/230
asc=font['OS/2'].sTypoAscender; desc=-font['OS/2'].sTypoDescender
baseline=75-SIZE/2+(SIZE-(asc+desc)*PX)/2+asc*PX
TX=150+0-17
markp=lambda body: f'<g transform="translate({f(15*k)} 0) scale({f(k)})">{body}</g>'
wordd=d(xf(word,1,0,0,1,TX,baseline)); wordd_light=d(xf(word_light,1,0,0,1,TX,baseline))
wb=xf(word,1,0,0,1,TX,baseline).bounds
LX0=min(MX0*k+15*k,wb[0]); LY0=min(MY0*k,wb[1]); LX1=max(MX1*k+15*k,wb[2]); LY1=max(MY1*k,wb[3])
pad=(LY1-LY0)*0.12
lvb=(LX0-pad,LY0-pad,LX1-LX0+2*pad,LY1-LY0+2*pad)
def lockup(body,wc,bg=None,light=False):
    r=f'<rect x="{f(lvb[0])}" y="{f(lvb[1])}" width="{f(lvb[2])}" height="{f(lvb[3])}" fill="{bg}"/>' if bg else ''
    return svg(lvb,r+markp(body)+f'<path fill="{wc}" d="{wordd_light if light else wordd}"/>')
files['humpback-lockup.svg']=lockup(mark(),NAVY)
files['humpback-lockup-on-dark.svg']=lockup(mark(),FOAM,NAVY,light=True)
files['humpback-lockup-navy.svg']=lockup(mark(single=NAVY),NAVY)
files['humpback-lockup-white.svg']=lockup(mark(single=WHITE),WHITE,light=True)
wbb=word.bounds; p2=(wbb[3]-wbb[1])*0.1
for c,n in ((NAVY,'navy'),(WHITE,'white'),(FOAM,'foam')):
    files[f'humpback-wordmark-{n}.svg']=svg((wbb[0]-p2,wbb[1]-p2,wbb[2]-wbb[0]+2*p2,wbb[3]-wbb[1]+2*p2),f'<path fill="{c}" d="{d(word if n=="navy" else word_light)}"/>')
if __name__ == '__main__':   # loaders.py imports this file for its shapes without writing anything
    for n,c in files.items(): open(f'{OUT}/svg/{n}','w').write(c)
    print('wrote',len(files),'SVGs')


# ---------- PNG + ICO exports ----------
def png(svg_name, out_name, w=None, h=None):
    args = ['rsvg-convert']
    if w: args += ['-w', str(w)]
    if h: args += ['-h', str(h)]
    subprocess.run(args + [f'{OUT}/svg/{svg_name}', '-o', f'{OUT}/png/{out_name}'], check=True)

if __name__ != '__main__':
    pass
elif shutil.which('rsvg-convert'):
    for n in (16, 32, 48, 64, 180, 192, 512, 1024):
        png('humpback-app-icon.svg', f'app-icon-{n}.png', n, n)
    for n in (180, 512, 1024):
        png('humpback-app-icon-rounded.svg', f'app-icon-rounded-{n}.png', n, n)
    png('humpback-app-icon-light.svg', 'app-icon-light-1024.png', 1024, 1024)
    for v in ('mark', 'mark-navy', 'mark-white', 'mark-coral'):
        png(f'humpback-{v}.svg', f'{v}-1024.png', h=1024)
    png('humpback-fin-white.svg', 'fin-white-1024.png', h=1024)
    for v in ('lockup', 'lockup-on-dark', 'lockup-navy', 'lockup-white'):
        png(f'humpback-{v}.svg', f'{v}-2000.png', w=2000)
    for v in ('navy', 'white', 'foam'):
        png(f'humpback-wordmark-{v}.svg', f'wordmark-{v}-1600.png', w=1600)
    from PIL import Image
    png('favicon.svg', 'favicon-48.png', 48, 48)
    Image.open(f'{OUT}/png/favicon-48.png').save(f'{OUT}/favicon.ico', sizes=[(16, 16), (32, 32), (48, 48)])
    os.remove(f'{OUT}/png/favicon-48.png')
    # The desktop app's Mac menu bar icon: a template image, black and see-through, the fin
    # 17 points tall on an 18-point square (and twice that for sharp screens).
    shape = Image.open(f'{OUT}/png/fin-white-1024.png').getchannel('A')
    shape = shape.crop(shape.getbbox())
    for scale, suffix in ((1, ''), (2, '@2x')):
        box, f = 18 * scale, 17 * scale / max(shape.size)
        alpha = shape.resize((round(shape.width * f), round(shape.height * f)), Image.LANCZOS)
        glyph = Image.new('RGBA', alpha.size, (0, 0, 0, 255))
        glyph.putalpha(alpha)
        tray = Image.new('RGBA', (box, box), (0, 0, 0, 0))
        tray.paste(glyph, ((box - glyph.width) // 2, (box - glyph.height) // 2))
        tray.save(Path(OUT).parents[1] / 'clients' / 'desktop' / 'build' / f'trayTemplate{suffix}.png')
    print('wrote PNGs, favicon.ico and the menu bar icon')
else:
    print('rsvg-convert not found: skipped PNG and ICO exports')
