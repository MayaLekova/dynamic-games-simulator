"""Plot average per-run dispersion and the pooled balance distributions."""

import argparse
import math
import numpy as np
from reportlab.graphics.shapes import Drawing,String,Line,Rect,PolyLine,Circle
from reportlab.lib.colors import HexColor
from compute_late_stability import add_path_arguments, load_plot_inputs, save_figure

parser = argparse.ArgumentParser(description=__doc__)
add_path_arguments(parser)
args = parser.parse_args()
csv_prefix = f"export{args.infix}"
results, snapshots, OUT = load_plot_inputs(parser, args, (
    'late_stability.png', 'late_stability.svg',
), csv_prefix)
records = results['checkpoints']
times = results['times']
reference = results['stability']['reference_checkpoint']
INK=HexColor('#1b2a3a'); MUTED=HexColor('#526475'); GRID=HexColor('#dce3e9')
BLUE=HexColor('#356d9d'); ORANGE=HexColor('#bc7029'); GREEN=HexColor('#2d806a'); GRAY=HexColor('#b2bcc6')

def text(d,x,y,s,size=11,color=INK,anchor='start',bold=False):
    d.add(String(x,y,s,fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,fillColor=color,textAnchor=anchor))

def line(d,x,y,x2,y2,color=GRID,width=.7,dash=None):
    kw=dict(strokeColor=color,strokeWidth=width)
    if dash:
        d.add(PolyLine([x,y,x2,y2], strokeDashArray=dash, fillColor=None, **kw))
    else:
        d.add(Line(x,y,x2,y2,**kw))

def axes(d,x,y,w,h,xlim,ylim,xticks,yticks,xlabel,ylabel):
    xx=lambda v:x+(v-xlim[0])/(xlim[1]-xlim[0])*w
    yy=lambda v:y+(v-ylim[0])/(ylim[1]-ylim[0])*h
    for v in yticks:
        line(d,x,yy(v),x+w,yy(v));text(d,x-8,yy(v)-3,f'{v:g}',10,MUTED,'end')
    line(d,x,y,x+w,y,INK);line(d,x,y,x,y+h,INK)
    for v in xticks:
        line(d,xx(v),y,xx(v),y-4,INK);text(d,xx(v),y-19,f'{v:g}',10,MUTED,'middle')
    text(d,x+w/2,y-42,xlabel,11,MUTED,'middle')
    text(d,x,y+h+15,ylabel,10,MUTED)
    return xx,yy

d=Drawing(1100,510)
d.add(Rect(0,0,1100,510,fillColor=HexColor('#ffffff'),strokeColor=None))
text(d,35,478,'Karma balance distributions over time',22,bold=True)
text(d,35,452,f"{len(times)} checkpoints from {results['runs']} aligned runs. "
     f"Each checkpoint contains {snapshots[0].size:,} balances.",12,MUTED)

x,y,w,h=68,145,430,228
text(d,x,409,'A. Average per-run standard deviation',14,bold=True)
lowest = min(record['mean_per_run_sd_ci95'][0] for record in records)
highest = max(record['mean_per_run_sd_ci95'][1] for record in records)
tick = max(1, math.ceil((highest - lowest) / 4))
ymin = max(0, math.floor((lowest - tick / 4) / tick) * tick)
ymax = math.ceil((highest + tick / 4) / tick) * tick
thousands = [iteration / 1000 for iteration in times]
xx,yy=axes(d,x,y,w,h,(thousands[0]-.3,thousands[-1]+.3),(ymin,ymax),thousands,
           range(ymin,ymax+1,tick),'Iterations (thousands)','Mean within-run SD (karma)')
line(d,xx(reference/1000),y,xx(reference/1000),y+h,GRAY,1,[3,3])
pts=[]
for record in records:
    t = record['iteration'] / 1000
    lo,hi = record['mean_per_run_sd_ci95']
    line(d,xx(t),yy(lo),xx(t),yy(hi),BLUE,1)
    line(d,xx(t)-4,yy(lo),xx(t)+4,yy(lo),BLUE,1)
    line(d,xx(t)-4,yy(hi),xx(t)+4,yy(hi),BLUE,1)
    pts.extend([xx(t), yy(record['mean_per_run_sd'])])
d.add(PolyLine(pts,strokeColor=BLUE,strokeWidth=1.5,fillColor=None))
for px,py in zip(pts[::2], pts[1::2]):
    d.add(Circle(px,py,3,fillColor=BLUE,strokeColor=None))
deviation = results['stability']['maximum_relative_deviation']
if deviation is None:
    text(d,x,90,f'Relative deviation is undefined at the {reference:,}-iteration reference.',11,MUTED)
else:
    text(d,x,90,f'Largest relative deviation from {reference:,} iterations is {deviation:.2%}.',11,MUTED)
text(d,x,72,'Bars show pointwise 95% bootstrap intervals from resampling whole runs.',10,MUTED)

x,y,w,h=603,145,445,228
text(d,x,409,'B. Cumulative balance distributions',14,bold=True)
minimum = min(0, min(float(snapshot.min()) for snapshot in snapshots))
maximum = max(float(snapshot.max()) for snapshot in snapshots)
step = max(1, math.ceil((maximum - minimum) / 500)) * 100 if maximum - minimum >= 100 else 20
xmin = math.floor(minimum / step) * step
xmax = max(xmin + step, math.ceil(maximum / step) * step)
xx,yy=axes(d,x,y,w,h,(xmin,xmax),(0,100),range(xmin,xmax+1,step),[0,25,50,75,100],
           'Karma balance (full observed range shown)','Percent of balances at or below x')
highlighted = {times[0]: ORANGE, times[-1]: GREEN, reference: BLUE}
for iteration, snapshot in sorted(zip(times, snapshots), key=lambda item: item[0] in highlighted):
    values,counts=np.unique(snapshot,return_counts=True)
    cumulative=np.cumsum(counts)/snapshot.size*100
    coords=[xx(xmin),yy(0)]
    previous=0
    for v,cum in zip(values,cumulative):
        coords.extend([xx(v),yy(previous),xx(v),yy(cum)])
        previous=cum
    coords.extend([xx(xmax),yy(100)])
    color = highlighted.get(iteration, GRAY)
    width = 1.4 if iteration in highlighted else .65
    d.add(PolyLine(coords,strokeColor=color,strokeWidth=width,fillColor=None))
legend = [(f'{iteration:,}', highlighted[iteration]) for iteration in sorted(highlighted)]
legend.append(('Other checkpoints',GRAY))
for j,(label,color) in enumerate(legend):
    lx=x+j*109
    line(d,lx,91,lx+20,91,color,2);text(d,lx+26,87,label,10,MUTED)
text(d,x,62,'Each curve pools the user balances from all runs at one checkpoint.',11,MUTED)
save_figure(d, OUT/'late_stability.png', OUT/'late_stability.svg')
print(f'Saved late-stability figure to {OUT.resolve()}')
