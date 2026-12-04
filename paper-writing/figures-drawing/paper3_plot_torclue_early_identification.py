#!/usr/bin/env python3
"""Plot the registered early decision curves and observed two-unit state distributions."""

import argparse
import csv
from pathlib import Path
import sys

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, NullLocator, PercentFormatter
import numpy as np


METHODS = {
    "E0": ("Frozen R1b", "#424754", "-"),
    "E1": ("Time-fit R1b", "#31558e", "-"),
    "E2": ("16 events", "#8a586e", "--"),
    "E3": ("Two units", "#057e72", "-"),
    "E4": ("Unordered units", "#4e917e", ":"),
    "E5": ("Pooled units", "#8c969b", "-."),
}
TIME_TICKS = (0.5, 1, 2, 3, 5, 10)
WIDTH = 188 / 25.4
HEIGHT = 121 / 25.4


def setup():
    mpl.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial", "sans-serif"],
        "font.size": 7, "axes.labelsize": 7, "axes.titlesize": 7.4,
        "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6.5,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": .65, "xtick.major.width": .6, "ytick.major.width": .6,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "text.color":"#1d2831", "axes.labelcolor":"#1d2831",
        "xtick.color":"#43505b", "ytick.color":"#43505b", "savefig.facecolor": "white",
    })


def grid(nrows=2, ncols=3, height=HEIGHT):
    fig, axes = plt.subplots(nrows, ncols, figsize=(WIDTH, height), squeeze=False)
    fig.subplots_adjust(left=.093, right=.969, top=.78, bottom=.145, wspace=.43, hspace=.59)
    for label, ax in zip("abcdefghijklmnopqrstuvwxyz", axes.flat):
        ax.text(-.18, 1.08, label, transform=ax.transAxes, weight="bold", fontsize=8,
                ha="left", va="baseline")
    return fig, axes


def heading(fig, title, subtitle):
    fig.text(.093,.947,title,ha="left",va="top",weight="bold",fontsize=10)
    fig.text(.093,.897,subtitle,ha="left",va="top",fontsize=6.8,color="#475967")


def time_axis(ax, ylabel, top=1.0, xlabel=False):
    ax.set_xscale("log", base=2)
    ax.set_xlim(.465,10.65)
    ax.xaxis.set_major_locator(FixedLocator(TIME_TICKS))
    ax.set_xticklabels([f"{x:g}" for x in TIME_TICKS])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_ylim(0,top)
    ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
    ax.set_ylabel(ylabel)
    if xlabel:
        ax.set_xlabel("Budget (s)")
    ax.grid(axis="y",color="#e3e8eb",linewidth=.5)
    ax.set_axisbelow(True)


def matching(rows, **fields):
    return [r for r in rows if all(r[k] == str(v) for k,v in fields.items())]


def numeric(rows, key):
    return np.array([float(r[key]) if r[key] else np.nan for r in rows])


def budgets(rows):
    if any(int(r["budget_ms"]) <= 0 for r in rows):
        raise ValueError("The log-time panels require positive observation budgets")
    return sorted(rows,key=lambda r:int(r["budget_ms"]))


def line(ax, data, y, methods):
    for method in methods:
        source = budgets(matching(data,method=method))
        _,color,style = METHODS[method]
        ax.plot(numeric(source,"budget_ms")/1000,numeric(source,y),color=color,linestyle=style,
                marker="o" if method in ("E1","E3") else None,markersize=2.1,
                linewidth=1.35 if method in ("E1","E3") else .95)


def method_legend(fig):
    handles = [Line2D([0],[0],color=color,linestyle=style,linewidth=1.4,label=f"{m}  {label}")
               for m,(label,color,style) in METHODS.items()]
    fig.legend(handles=handles,loc="upper center",bbox_to_anchor=(.532,.855),ncol=6,
               columnspacing=.9,handlelength=1.8,frameon=False)


def primary(data, difference):
    fig, axes = grid()
    heading(fig,"TorClue early identification from a verified SYN",
            "W4m site holdout · LightGBM source workpoints · 497 Pure and 497 ToP visits")
    method_legend(fig)
    panels = (
        ("BER on decisions","ber",tuple(METHODS)),
        ("Pure decision coverage","pure_coverage",("E0","E2","E3")),
        ("ToP decision coverage","top_coverage",("E0","E2","E3")),
        ("Balanced correct, all visits","balanced_correct",tuple(METHODS)),
    )
    for i, (title,key,selection) in enumerate(panels):
        ax = axes.flat[i]
        ax.set_title(title,loc="center",pad=5)
        upper = min(1.03,max(.18,np.nanmax(numeric(data,"ber"))+.08)) if key=="ber" else 1.03
        time_axis(ax,"Fraction",top=upper,xlabel=i>=3)
        line(ax,data,key,selection)
    ax = axes[1,1]
    ax.set_title("BER bounds, all visits",pad=5)
    time_axis(ax,"Possible BER",xlabel=True)
    for m in ("E1","E3"):
        q = budgets(matching(data,method=m))
        x,c = numeric(q,"budget_ms")/1000,METHODS[m][1]
        lo,hi = numeric(q,"ber_min"),numeric(q,"ber_max")
        ax.fill_between(x,lo,hi,color=c,alpha=.16,linewidth=0)
        ax.plot(x,lo,color=c,linewidth=1.05)
        ax.plot(x,hi,color=c,linewidth=1.05)
    ax = axes[1,2]
    ax.set_title("Paired BER difference",pad=5)
    time_axis(ax,"E3 minus reference (pp)",xlabel=True)
    ax.yaxis.set_major_formatter(mpl.ticker.FormatStrFormatter("%g"))
    ax.axhline(0,color="#bac5cd",linewidth=.7)
    extent = [0]
    for m in ("E1","E5"):
        q = budgets(matching(difference,reference=m,method="E3"))
        x = numeric(q,"budget_ms")/1000
        color = METHODS[m][1]
        delta,lo,hi = (100*numeric(q,k) for k in ("delta_ber","ber_delta_lo","ber_delta_hi"))
        ax.plot(x,delta,color=color,linewidth=1.1,marker="o",markersize=2)
        ax.fill_between(x,lo,hi,color=color,alpha=.15,linewidth=0)
        extent.extend(np.r_[delta,lo,hi])
    low,high = np.nanmin(extent),np.nanmax(extent)
    pad = max(.5,(high-low)*.05)
    ax.set_ylim(low-pad,high+pad)
    fig.text(.093,.042,"Coverage curves for E3–E5 share confirmation times. Panel f bands are paired site bootstrap intervals.",
             fontsize=6.4,color="#475967")
    return fig


def outcome(data):
    fig, axes = grid()
    heading(fig,"What each early policy has decided",
            "W4m site holdout · LightGBM · Fractions use the complete denominator within each class")
    categories = {"correct":("#057e72","Correct"),"wrong":("#b45148","Wrong"),"pending":("#768698","Pending")}
    handles = [Line2D([0],[0],color=color,label=label) for color,label in categories.values()]
    handles += [Line2D([0],[0],color="#37444f",linestyle=s,label=y) for s,y in (("-","Pure"),("--","ToP"))]
    fig.legend(handles=handles,loc="upper center",bbox_to_anchor=(.535,.855),ncol=5,frameon=False)
    if len(METHODS) != axes.size:
        raise ValueError("The outcome grid must contain one panel per method")
    for i,(method,ax) in enumerate(zip(METHODS,axes.flat)):
        q = budgets(matching(data,method=method))
        ax.set_title(f"{method}  {METHODS[method][0]}",pad=5)
        time_axis(ax,"Fraction",top=1.03,xlabel=i>=3)
        for label,style in (("pure","-"),("top","--")):
            for key,(color,_) in categories.items():
                ax.plot(numeric(q,"budget_ms")/1000,numeric(q,f"{label}_{key}"),color=color,linestyle=style,linewidth=1.1)
    return fig


def timing(cdf):
    fig, axes = grid(1,2,3.65)
    fig.subplots_adjust(bottom=.20, top=.71, wspace=.37)
    heading(fig,"Empirical time to first decision",
            "W4m site holdout · E0 and E1 use their 5 s settings · Pending visits stay in the denominator")
    method_legend(fig)
    for label,ax in enumerate(axes.flat):
        ax.set_title(("Pure","ToP")[label],pad=5)
        for method,(_,color,style) in METHODS.items():
            q = matching(cdf,method=method,label=label)
            ax.step(numeric(q,"seconds"),numeric(q,"decided"),where="post",color=color,linestyle=style,linewidth=1.15)
        ax.set(xlabel="Decision time (s)",ylabel="Decided",xlim=(0,10),ylim=(0,1.025),xticks=(0,1,2,3,5,10))
        ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
        ax.grid(axis="y",color="#e3e8eb",linewidth=.5)
        ax.set_axisbelow(True)
    fig.text(.093,.058,"The fixed and shared-confirmation curves can coincide.",fontsize=6.4,color="#475967")
    return fig


def heatmap(data, rep):
    fig, axes = grid(height=5.5)
    fig.subplots_adjust(left=.103,right=.856,top=.82,bottom=.15,wspace=.36,hspace=.42)
    word = "Ordered" if rep=="ordered" else "Unordered"
    heading(fig,f"{word} two-unit states at the 5 s cap",
            "Observed probability within each class and workload · Counts use the same scoring support as the state analysis")
    data = matching(data,carrier="all",budget_ms=5000,representation=rep)
    upper = np.nanmax(numeric(data,"probability"))
    cmap = mpl.colormaps["Blues"].copy()
    cmap.set_bad("#eff2f3")
    for label in range(2):
        for j,w in enumerate(("W1","W2","W4m")):
            ax = axes[label,j]
            group = matching(data,label=label,workload=w)
            matrix = np.zeros((8,8))
            matrix[numeric(group,"z1").astype(int),numeric(group,"z0").astype(int)] = numeric(group,"probability")
            if rep=="unordered":
                matrix = np.ma.masked_where(np.fromfunction(lambda y,x:x>y,(8,8)),matrix)
            im = ax.imshow(matrix,vmin=0,vmax=upper,cmap=cmap,origin="lower",
                           interpolation="nearest",aspect="equal",extent=(-.5,7.5,-.5,7.5))
            n = int(numeric(group,"count").sum())
            ax.set_title(f"{w}  ·  {('Pure','ToP')[label]}  ·  n={n:,}",pad=5)
            ax.set(xticks=range(8),yticks=range(8))
            ax.tick_params(length=2)
            if label:
                ax.set_xlabel("First bin" if rep=="ordered" else "Lower bin")
            if j==0:
                ax.set_ylabel("Second bin" if rep=="ordered" else "Higher bin")
            for spine in ax.spines.values():
                spine.set_visible(True)
                spine.set_color("#d4dce1")
    cax = fig.add_axes([.889,.235,.018,.506],label="<colorbar states>")
    cbar = fig.colorbar(im,cax=cax,format=PercentFormatter(1,decimals=0))
    cbar.set_label("Within-class probability",rotation=90,rotation_mode="anchor")
    fig.text(.103,.05,"Every observed state is included. Unordered states use the lower and higher of the two bins.",
             fontsize=6.4,color="#475967")
    return fig


def export(path, figures, prefix, qa=None, audit_tools=None):
    if path.exists():
        raise FileExistsError(path)
    if qa is not None:
        if audit_tools is None:
            raise ValueError("Provide the panel-audit script directory with the QA output directory")
        sys.path.insert(0,str(audit_tools))
        from audit_panel_alignment import require_matplotlib_panel_alignment
        for i,fig in enumerate(figures,1):
            require_matplotlib_panel_alignment(
                fig,json_out=qa/f"{prefix}-{i}-alignment.json",require_panel_labels=True,strict=True,
            )
            fig.savefig(qa/f"{prefix}-{i}-preview.png",dpi=300)
            fig.savefig(qa/f"{prefix}-{i}.svg")
    with PdfPages(path) as pdf:
        for fig in figures:
            pdf.savefig(fig)
            plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--qa",type=Path)
    p.add_argument("--audit-tools",type=Path)
    args = p.parse_args()
    setup()
    def read(path):
        with path.open(newline="") as fh:
            return list(csv.DictReader(fh))
    def site(path):
        return matching(read(path),study="site",head="lightgbm")
    baseline = args.evidence/"early-evaluation"
    metrics = site(baseline/"metrics.csv")
    contrasts = site(baseline/"contrasts.csv")
    cdf = site(baseline/"decision-cdf.csv")
    states = read(args.evidence/"early-states"/"state-distribution.csv")
    if args.qa:
        args.qa.mkdir(parents=True,exist_ok=False)
    time = [primary(metrics,contrasts),outcome(metrics),timing(cdf)]
    shapes = [heatmap(states,rep) for rep in ("ordered","unordered")]
    export(args.output/"2026-12-04-torclue-early-time-performance.pdf",time,"time",args.qa,args.audit_tools)
    export(args.output/"2026-12-04-torclue-two-unit-states.pdf",shapes,"states",args.qa,args.audit_tools)


if __name__=="__main__":
    main()
