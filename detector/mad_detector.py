#!/usr/bin/env python3
"""Explainable robust-z-score anomaly detector for KPulse windows."""
from __future__ import annotations
import argparse, json, math, statistics
from pathlib import Path
FEATURES = ("read_bytes_rate", "write_bytes_rate", "read_latency_p95_ns", "write_latency_p95_ns", "io_errors_rate")

def _finite(value, field):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number

def median_absolute_deviation(values):
    sample = [_finite(value, "baseline value") for value in values]
    if not sample: raise ValueError("MAD requires at least one value")
    center = statistics.median(sample)
    return statistics.median(abs(value-center) for value in sample)

def robust_z_score(value, values):
    sample = [_finite(item, "baseline value") for item in values]
    if not sample: raise ValueError("robust z-score requires a non-empty baseline")
    center = statistics.median(sample); mad = median_absolute_deviation(sample)
    scale = mad if mad > 0 else max(abs(center) * 1e-9, 1e-9)
    return 0.6745 * (_finite(value, "value") - center) / scale

class MADDetector:
    def __init__(self, threshold=6.0):
        if not math.isfinite(threshold) or threshold <= 0: raise ValueError("threshold must be finite and positive")
        self.threshold=float(threshold); self._baseline={}
    def fit(self, rows):
        columns={feature:[] for feature in FEATURES}
        for row in rows:
            for feature in FEATURES:
                value=row.get(feature)
                if value is not None: columns[feature].append(_finite(value, feature))
        if not any(columns.values()): raise ValueError("baseline has no supported numeric features")
        self._baseline={feature:(statistics.median(values),median_absolute_deviation(values)) for feature,values in columns.items() if values}
        return self
    def score(self, row):
        if not self._baseline: raise RuntimeError("detector must be fitted before scoring")
        scores={}
        for feature,(center,mad) in self._baseline.items():
            if row.get(feature) is None: continue
            value=_finite(row[feature], feature); scale=mad if mad > 0 else max(abs(center)*1e-9,1e-9)
            scores[feature]=0.6745*(value-center)/scale
        if not scores: raise ValueError("row has no supported numeric features")
        top=max(scores,key=lambda name:abs(scores[name])); anomaly_score=max(abs(score) for score in scores.values())
        return {**dict(row),"anomaly":anomaly_score >= self.threshold,"anomaly_score":anomaly_score,"reason":top,"reason_z":scores[top]}

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--input',type=Path,required=True); parser.add_argument('--output',type=Path,required=True); parser.add_argument('--baseline-rows',type=int,default=20); parser.add_argument('--threshold',type=float,default=6.0); args=parser.parse_args()
    with args.input.open(encoding='utf-8') as stream: rows=[json.loads(line) for line in stream if line.strip()]
    if args.baseline_rows < 1 or len(rows) <= args.baseline_rows: raise SystemExit('input must contain baseline rows and at least one scoring row')
    detector=MADDetector(args.threshold).fit(rows[:args.baseline_rows]); args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('w',encoding='utf-8') as stream:
        for row in rows[args.baseline_rows:]: stream.write(json.dumps(detector.score(row),sort_keys=True,allow_nan=False)+'\n')
    return 0
if __name__ == '__main__': raise SystemExit(main())
