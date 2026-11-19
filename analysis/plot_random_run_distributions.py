"""Overlay ten frequency polygons for one reproducibly random simulation run."""
import argparse
import csv
import json
import math
import numpy as np
from reportlab.graphics.shapes import Drawing,String,Line,Rect,PolyLine,Circle,Group
from reportlab.lib.colors import HexColor
from compute_late_stability import BOOTSTRAP_SEED, add_path_arguments, load_plot_inputs, save_figure

parser = argparse.ArgumentParser(description=__doc__)
add_path_arguments(parser)
args = parser.parse_args()
csv_prefix = f"export{args.infix}"
results, snapshots, OUT = load_plot_inputs(parser, args, (
    'random_run_frequency_curves.png', 'random_run_frequency_curves.svg',
    'random_run_frequency_counts.csv', 'random_run_frequency_metadata.json',
), csv_prefix)
TIMES = results['times']
num_runs, users_per_run = snapshots[0].shape
initial_karma = results['initial_karma']
SEED = BOOTSTRAP_SEED
rng=np.random.default_rng(SEED)
run_index = int(rng.integers(num_runs))
balances = np.stack([snapshot[run_index] for snapshot in snapshots])

# Figure 5 in the older PDF used nine equal-width bins from 0 to 120.
# Keep that width, extending one shared grid to include every selected balance.
bin_width=120/9
xmin = min(0, math.floor(float(balances.min()) / bin_width) * bin_width)
display_span = math.ceil((max(float(balances.max()), initial_karma) - xmin) / 50) * 50
n_bins = math.ceil(display_span / bin_width)
edges = xmin + np.arange(n_bins + 1, dtype=float) * bin_width
xmax = edges[-1]
centers=(edges[:-1]+edges[1:])/2
counts=np.stack([np.histogram(row,bins=edges)[0] for row in balances])
assert np.all(counts.sum(axis=1)==users_per_run)
assert np.all((balances>=edges[0])&(balances<=edges[-1]))
# Independently verify that each value belongs to exactly one recorded bin.
for row,histogram in zip(balances,counts):
    manual=np.zeros(n_bins,dtype=int)
    for value in row:
        manual[min(int(np.searchsorted(edges,value,side='right')-1),n_bins-1)]+=1
    assert np.array_equal(manual,histogram)

with (OUT/'random_run_frequency_counts.csv').open('w',newline='',encoding='utf-8') as f:
    writer=csv.writer(f)
    writer.writerow(['bin_left','bin_right','bin_center']+[f'iteration_{t}' for t in TIMES])
    writer.writerows([[float(edges[i]),float(edges[i+1]),float(centers[i])]+counts[:,i].tolist() for i in range(n_bins)])
metadata=dict(selected_run_1based=run_index+1,random_seed=SEED,
    selection=f'First uniform integer draw over {num_runs} rows using numpy.default_rng(seed).',
    same_run_across_files_confirmed_by_user=True,users_per_curve=users_per_run,times=TIMES,
    bin_width=bin_width,bin_edges=edges.tolist(),bin_centers=centers.tolist(),counts=counts.tolist(),
    reference_karma=initial_karma,x_tick_positions=centers.tolist(),x_tick_spacing=bin_width,
    plotted_minimum=float(balances.min()),plotted_maximum=float(balances.max()),
    per_checkpoint_minimum=balances.min(axis=1).tolist(),per_checkpoint_maximum=balances.max(axis=1).tolist(),
    complete_counts_per_curve=counts.sum(axis=1).tolist(),source_hashes=results['raw_hashes'])
(OUT/'random_run_frequency_metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')

INK=HexColor('#1b2a3a');MUTED=HexColor('#526475');GRID=HexColor('#dce3e9')
REFERENCE=HexColor('#a8afb8')
PALETTE=[HexColor(x) for x in ['#1f77b4','#e78116','#2ca02c','#d62728','#9467bd',
                             '#8c564b','#d45ba6','#636363','#9b8a00','#13a0ae']]
d=Drawing(1280,770)
d.add(Rect(0,0,1280,770,fillColor=HexColor('#ffffff'),strokeColor=None))
def text(x,y,label,size=12,color=INK,anchor='start',bold=False):
    d.add(String(x,y,label,fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,fillColor=color,textAnchor=anchor))
def line(x,y,x2,y2,color=GRID,width=.8,dash=None):
    options=dict(strokeColor=color,strokeWidth=width)
    if dash:
        options['strokeDashArray']=dash
        # An open path keeps the dash gaps clear in the exported SVG.
        d.add(PolyLine([x,y,x2,y2],fillColor=None,**options))
    else:
        d.add(Line(x,y,x2,y2,**options))
text(40,728,'Karma distributions through time: one randomly selected run',25,bold=True)
text(40,697,f'Run {run_index+1} of {num_runs}. Each curve shows {users_per_run} user balances at one checkpoint.',14,MUTED)

x,y,w,h=90,160,960,470
ymax=math.ceil((int(counts.max())+1)/5)*5
xx=lambda value:x+(value-xmin)/(xmax-xmin)*w
yy=lambda value:y+value/ymax*h
for v in range(0,ymax+1,5):
    line(x,yy(v),x+w,yy(v));text(x-12,yy(v)-4,str(v),12,MUTED,'end')
for center in centers:
    line(xx(center),y,xx(center),y+h,HexColor('#edf0f3'),.6)
line(x,y,x+w,y,INK);line(x,y,x,y+h,INK)
for center in centers:
    line(xx(center),y,xx(center),y-5,INK)
    label=f'{center:.2f}'.rstrip('0').rstrip('.')
    angle=math.radians(55)
    group=Group(String(0,0,label,fontName='Helvetica',fontSize=10.5,fillColor=MUTED,textAnchor='end'))
    group.transform=(math.cos(angle),math.sin(angle),-math.sin(angle),math.cos(angle),xx(center),y-12)
    d.add(group)
text(x+w/2,y-76,'Karma balance (bin centres spaced every 13.33 points)',14,MUTED,'middle')
text(x,y+h+20,'Number of users per bin',13,MUTED)

line(xx(initial_karma),y,xx(initial_karma),y+h,REFERENCE,1.0,[5,5])
text(xx(initial_karma)+8,y+h-20,f'Initial karma = {initial_karma}',12,MUTED)

for t,histogram,color in zip(TIMES,counts,PALETTE):
    coords=[]
    for center,count in zip(centers,histogram):coords.extend([xx(center),yy(count)])
    d.add(PolyLine(coords,strokeColor=color,strokeWidth=1.6,fillColor=None))
    for center,count in zip(centers,histogram):
        d.add(Circle(xx(center),yy(count),2.7,fillColor=color,strokeColor=HexColor('#ffffff'),strokeWidth=.35))

legend_x=1090
text(legend_x,630,'Iterations',14,bold=True)
for j,(t,color) in enumerate(zip(TIMES,PALETTE)):
    ly=594-j*37
    line(legend_x,ly,legend_x+37,ly,color,1.8)
    d.add(Circle(legend_x+18.5,ly,3,fillColor=color,strokeColor=None))
    text(legend_x+49,ly-4,f'{t:,}',13)
line(legend_x,207,legend_x+37,207,REFERENCE,1.0,[5,5])
text(legend_x+49,203,f'Initial: {initial_karma}',12)

text(40,60,f'Common bins of 13.33 karma. All {users_per_run} users are counted at every checkpoint.',12,MUTED)
text(40,35,f'Uniform random selection with seed {SEED}. Straight segments connect all adjacent bin counts.',11,MUTED)
save_figure(d, OUT/'random_run_frequency_curves.png', OUT/'random_run_frequency_curves.svg')
print(json.dumps(dict(run_1based=run_index+1,seed=SEED,bin_width=bin_width,
                     x_range=[xmin,xmax],y_range=[0,ymax],counts_per_curve=counts.sum(axis=1).tolist(),
                     maximum_balance=float(balances.max()),output_dir=str(OUT.resolve())),indent=2))
