#!/usr/bin/env python3
"""Render actual S18-METHOD-v1.3 results; never change scientific decisions."""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

os.environ.setdefault('MPLBACKEND', 'Agg')
os.environ.setdefault('MPLCONFIGDIR', str(Path(__file__).resolve().parent / 'mplconfig'))
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

METHODS = ('A0', 'A1', 'A2', 'P1')
COLORS = {'A0': '#7A7A7A', 'A1': '#9A7034', 'A2': '#4477AA', 'P1': '#117766'}
MARKERS = {'A0': 'x', 'A1': 's', 'A2': '^', 'P1': 'o'}
OFFSETS = {'A0': -.24, 'A1': -.08, 'A2': .08, 'P1': .24}
MAX_PACKAGE = 50 * 1024 * 1024
plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
    'font.size': 9, 'axes.labelsize': 9, 'axes.titlesize': 10,
    'legend.fontsize': 8, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'axes.spines.right': False, 'axes.spines.top': False,
    'axes.linewidth': .7, 'pdf.fonttype': 42, 'svg.fonttype': 'none',
    'savefig.facecolor': 'white'})


def read_csv(path):
    path = Path(path)
    if not path.is_file():
        return []
    with path.open(encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def read_json(path, default=None):
    path = Path(path)
    if not path.is_file():
        return {} if default is None else default
    with path.open(encoding='utf-8-sig') as fh:
        return json.load(fh)


def get(row, *keys, default=None):
    for key in keys:
        if key in row and row[key] is not None and str(row[key]).strip() not in ('', 'null', 'None', 'nan', 'NaN'):
            return row[key]
    low = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        value = low.get(key.lower())
        if value is not None and str(value).strip() not in ('', 'null', 'None', 'nan', 'NaN'):
            return value
    return default


def number(row, *keys):
    try:
        value = float(get(row, *keys))
        return value if math.isfinite(value) else np.nan
    except (TypeError, ValueError):
        return np.nan


def yes(value):
    return str(value).strip().upper() in ('TRUE', '1', 'PASS', 'PASSED', 'CAL_PASS', 'VALID', 'NUMERICAL_RECOVERY')


def calibration_pass(value):
    return str(value).strip().upper() in ('PASS_NUMERICAL_CALIBRATION', 'PASS', 'PASSED', 'CAL_PASS')


def execution_complete(value):
    return str(value).strip().upper() in ('COMPLETE', 'COMPLETED')


def window(row):
    v = number(row, 'window_var', 'window_id', 'var')
    return int(v) if np.isfinite(v) else -1


def method(row):
    return str(get(row, 'method', 'method_id', default=''))


def finite_xy(rows, xkeys, ykeys):
    x = np.array([number(r, *xkeys) for r in rows])
    y = np.array([number(r, *ykeys) for r in rows])
    keep = np.isfinite(x) & np.isfinite(y)
    return x[keep], y[keep], int((~keep).sum())


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def empty(ax, message='No finite result supplied'):
    ax.text(.5, .5, message, ha='center', va='center', transform=ax.transAxes,
            color='#666666', fontsize=9)


def image_axis(ax):
    ax.set_xlim(-.65, 20.65)
    ax.set_xticks(np.arange(21))
    ax.set_xlabel('Image ID (not observation time)')
    ax.grid(axis='y', color='#E7E7E7', lw=.5)


def new_fig(nrows=1, ncols=1, height=4.4):
    # Fixed GridSpec rectangles make repeated panels comparable after rendering.
    fig, axes = plt.subplots(nrows, ncols, figsize=(9.0, height), squeeze=False)
    fig.subplots_adjust(left=.09, right=.985, bottom=.14, top=.84,
                        wspace=.32, hspace=.62)
    return fig, axes


def source_note(fig, text):
    fig.text(.09, .045, text, va='bottom', fontsize=8, color='#555555')


def discover_qa(qa_dir):
    if qa_dir:
        return Path(qa_dir)
    base = Path(__file__).resolve().parent
    for candidate in (base / 'figure_qa_tools', base / 'tools', base):
        if (candidate / 'audit_panel_alignment.py').is_file():
            return candidate
    return None


def save_figure(fig, stem, qa_dir, notes, comparable_axes=None):
    stem = Path(stem)
    fig.canvas.draw()
    audit = {'stem': stem.name, 'backend': 'matplotlib', 'source_rows': notes,
             'alignment': 'NOT_AUDITABLE', 'pdf_text': 'NOT_AUDITABLE',
             'pdf_collisions': 'NOT_AUDITABLE'}
    # Record actual rendered plot rectangles even when optional audit code is absent.
    rects = []
    for i, ax in enumerate(fig.axes):
        b = ax.get_position()
        rects.append({'panel': i, 'x_pt': b.x0 * fig.get_figwidth() * 72,
                      'y_pt': b.y0 * fig.get_figheight() * 72,
                      'width_pt': b.width * fig.get_figwidth() * 72,
                      'height_pt': b.height * fig.get_figheight() * 72})
    native = {'rectangles': rects, 'tolerance_pt': 1.5, 'status': 'PASS'}
    if len(rects) > 1:
        for key in ('width_pt', 'height_pt'):
            if max(r[key] for r in rects) - min(r[key] for r in rects) > 1.5:
                native['status'] = 'FAIL_UNEXPECTED_PANEL_DIMENSION'
    dump(str(stem) + '.rendered_rectangles.json', native)
    if native['status'] != 'PASS':
        raise RuntimeError('Rendered plot rectangles do not align: ' + stem.name)
    if qa_dir and (qa_dir / 'audit_panel_alignment.py').is_file():
        spec = importlib.util.spec_from_file_location('s18_alignment', qa_dir / 'audit_panel_alignment.py')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        mod.require_matplotlib_panel_alignment(fig,
            json_out=str(stem) + '.alignment.json', tolerance_pt=1.5,
            gutter_tolerance_pt=1.5, strict=True)
        audit['alignment'] = 'PASS'
    else:
        audit['alignment_detail'] = 'Native equal-panel rectangle check passed; skill auditor unavailable.'
    for suffix in ('png', 'pdf', 'svg'):
        # Avoid tight bounding-box resizing: physical panel geometry stays fixed.
        fig.savefig(str(stem) + '.' + suffix, dpi=210)
    plt.close(fig)
    for script, key, args in (
        ('audit_pdf_text.py', 'pdf_text', []),
        ('audit_figure_collisions.py', 'pdf_collisions', ['--json-out', str(stem) + '.collision-audit.json'])):
        if qa_dir and (qa_dir / script).is_file():
            proc = subprocess.run([sys.executable, str(qa_dir / script), str(stem) + '.pdf'] + args,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=45)
            Path(str(stem) + '.' + key + '.txt').write_text(proc.stdout, encoding='utf-8')
            audit[key] = 'PASS' if proc.returncode == 0 else ('NOT_AUDITABLE' if proc.returncode == 2 else 'REVIEW_REQUIRED')
            audit[key + '_exit'] = proc.returncode
    return audit


def draw_method_comparison(products, metrics, paired, qa_dir):
    fig, axes = new_fig(1, 2, 4.6)
    keys = (('scatter_mag', 'scatter', 'scatter_reported'), ('SE_z', 'se_z', 'SE_z_estimate_diagnostic'))
    labels = ('Control residual scatter (mag)', 'Joint zero-point SE (mag)')
    bounds = (.03, .005)
    plotted = {}
    for panel, (ax, k, label, limit) in enumerate(zip(axes.flat, keys, labels, bounds)):
        count = 0
        for m in METHODS:
            rows = [r for r in metrics if method(r) == m and window(r) != 2]
            x = np.array([window(r) for r in rows], dtype=float)
            y = np.array([number(r, *k) for r in rows])
            keep = np.isfinite(y) & (x >= 0)
            count += int(keep.sum())
            ax.scatter(x[keep] + OFFSETS[m], y[keep], color=COLORS[m], marker=MARKERS[m],
                       s=19 if m == 'A0' else 24, label=m, zorder=3, linewidths=.8)
            plotted[m + ':' + k[0]] = int(keep.sum())
        ax.axhline(limit, color='#333333', ls='--', lw=.8, label='Required bound')
        if count == 0:
            empty(ax)
        image_axis(ax)
        ax.set_ylabel(label)
        ax.set_title(chr(97 + panel) + '  ' + ('Accuracy across 20 non-reference images' if panel == 0 else 'Calibration uncertainty'))
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='upper center',
               bbox_to_anchor=(.5, .98), ncol=5, frameon=False)
    source_note(fig, 'A0 is reused. var2 defines reference units; no reference calibration success is counted.\n'
                     'Each mark is one method/image estimate; missing metrics are not replaced with zero.')
    return save_figure(fig, products / 'METHOD_COMPARISON', qa_dir, plotted)


def draw_target(products, rows, result, qa_dir):
    selected = result.get('selected_method', 'UNSELECTED')
    fig, axes = new_fig(2, 1, 7.1)
    fig.subplots_adjust(left=.12, right=.975, bottom=.14, top=.85, hspace=.58)
    x = np.array([window(r) for r in rows], dtype=float)
    raw = np.array([number(r, 'F_raw', 'flux_raw', 'raw_flux') for r in rows])
    err = np.array([number(r, 'sigma_formal') for r in rows])
    finite = np.isfinite(raw) & (x >= 0)
    finiteerr = finite & np.isfinite(err) & (err >= 0)
    ax = axes[0, 0]
    ax.scatter(x[finite], raw[finite], s=25, color=COLORS.get(selected, '#4477AA'), zorder=3)
    ax.errorbar(x[finiteerr], raw[finiteerr], yerr=err[finiteerr], fmt='none',
                ecolor=COLORS.get(selected, '#4477AA'), capsize=2, lw=.8, zorder=2)
    ax.axhline(0, color='#888888', lw=.6)
    if not finite.any():
        empty(ax, 'No actual target flux supplied')
    ax.set_title('a  Actual signed raw flux; bars are formal errors only')
    ax.set_ylabel('Raw flux (selected-method units)')
    image_axis(ax)
    calibrated = np.array([number(r, 'f_cal') for r in rows])
    diagnostic = np.array([number(r, 'f_cal_diagnostic', 'candidate_f_cal_diagnostic') for r in rows])
    ax = axes[1, 0]
    strict = np.isfinite(calibrated) & np.array([calibration_pass(get(r, 'CAL_STATUS', 'cal_status')) or window(r) == 2 for r in rows])
    diag = np.isfinite(diagnostic) & ~strict
    # A finite f_cal on a failed row is not silently promoted; show it as diagnostic.
    diag_fallback = ~strict & ~diag & np.isfinite(calibrated)
    diagnostic[diag_fallback] = calibrated[diag_fallback]
    diag |= diag_fallback
    ax.scatter(x[diag], diagnostic[diag], s=31, facecolors='none', edgecolors='#9A7034',
               marker='o', linewidths=1.1, label='Diagnostic scale only')
    ax.scatter(x[strict], calibrated[strict], s=30, color=COLORS.get(selected, '#4477AA'),
               marker='o', label='Calibration passed / reference unit')
    recovered = np.array([yes(get(r, 'numerical_recovery')) for r in rows]) & strict
    if recovered.any():
        ax.scatter(x[recovered], calibrated[recovered], s=58, marker='s', facecolors='none',
                   edgecolors='#111111', linewidths=.9, label='Full numerical-recovery conditions')
    if not (strict | diag).any():
        empty(ax, 'No calibrated or diagnostic flux supplied')
    ax.axhline(0, color='#888888', lw=.6)
    ax.set_title('b  Relative calibration; no invented total error bars')
    ax.set_ylabel('Flux (selected-method var2 units)')
    image_axis(ax)
    fig.legend(*ax.get_legend_handles_labels(), loc='upper center',
               bbox_to_anchor=(.54, .935), ncol=3, fontsize=7.5, frameon=False)
    fig.suptitle('Source 18 | ' + str(selected) + ' | 21 fixed images | TIME_UNKNOWN',
                 fontsize=12, x=.12, ha='left', y=.975)
    source_note(fig, 'Image ID is an identifier, not observation order. Values are not connected.\n'
                     'Negative forced estimates are retained. Unknown shared-exposure and source-noise terms prevent total-error certification.')
    return save_figure(fig, products / 'SOURCE18_RESULT', qa_dir,
        {'rows': len(rows), 'raw_finite': int(finite.sum()), 'formal_error_drawn': int(finiteerr.sum()),
         'calibrated_or_reference': int(strict.sum()), 'diagnostic': int(diag.sum())})


def oof_rows(controls):
    out = []
    for row in controls:
        if str(get(row, 'role', default='')).upper() not in ('ZEROPOINT', 'CONTROL', 'ZERO'):
            continue
        if not np.isfinite(number(row, 'unclipped_oof_residual_mag', 'oof_residual_mag', 'residual_mag')):
            continue
        explicit = get(row, 'is_oof')
        if explicit is not None and not yes(explicit):
            continue
        f, mf = number(row, 'fold'), number(row, 'model_fold')
        if explicit is None and np.isfinite(mf) and mf >= 0 and (not np.isfinite(f) or f != mf):
            continue
        out.append(row)
    return out


def draw_residuals(products, controls, qa_dir):
    rows = oof_rows(controls)
    fig, axes = new_fig(1, 3, 4.5)
    fig.subplots_adjust(left=.08, right=.985, bottom=.17, top=.82, wspace=.42)
    counts = {}
    for k, ax in enumerate(axes.flat):
        count = 0
        for m in METHODS:
            rr = [r for r in rows if method(r) == m and window(r) != 2]
            xx, yy = [], []
            for row in rr:
                y = number(row, 'unclipped_oof_residual_mag', 'oof_residual_mag', 'residual_mag')
                if k == 0:
                    value = number(row, 'log_auto_area_ratio')
                    if not np.isfinite(value):
                        ratio = number(row, 'auto_area_ratio')
                        if np.isfinite(ratio) and ratio > 0:
                            value = np.log(ratio)
                elif k == 1:
                    value = number(row, 'local_background', 'local_background_at_source', 'background_residual')
                else:
                    value = number(row, 'reference_flux_corrected', 'reference_flux')
                    value = np.log10(value) if np.isfinite(value) and value > 0 else np.nan
                if np.isfinite(value) and np.isfinite(y):
                    xx.append(value)
                    yy.append(y)
            ax.scatter(xx, yy, s=6, c=COLORS[m], marker=MARKERS[m], alpha=.28,
                       rasterized=True, linewidths=.3, label=m)
            count += len(xx)
            counts[str(k) + ':' + m] = len(xx)
        if not count:
            empty(ax, 'Required residual covariate\nnot supplied')
        ax.axhline(0, color='#333333', lw=.6)
        ax.set_xlabel(('log(AUTO area / reference area)', 'Local residual background\n(pixel units)',
                       'log10(reference flux)\n(method units)')[k])
        ax.set_ylabel('Held-out residual (mag)')
        ax.set_title(('a  Old adaptive geometry', 'b  New background treatment', 'c  Brightness dependence')[k])
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='upper center', ncol=4,
               bbox_to_anchor=(.5, .98), frameon=False)
    source_note(fig, 'Only held-out control predictions are plotted; no residual-based clipping. Units differ between methods.\n'
                     'These associations describe estimator behaviour and do not establish physical causation.')
    return save_figure(fig, products / 'CONTROL_RESIDUAL_DIAGNOSTICS', qa_dir, counts)


def draw_noise(products, noise, qa_dir):
    fig, axes = new_fig(1, 2, 4.6)
    fig.subplots_adjust(left=.09, right=.985, bottom=.17, top=.81, wspace=.3)
    counts = {}
    for i, ax in enumerate(axes.flat):
        count = 0
        for m in METHODS[1:]:
            rows = [r for r in noise if method(r) == m]
            x, y = [], []
            for row in rows:
                v = number(row, *(['injection_bias_mag', 'injection_median_bias_mag', 'injection_response_bias_mag'] if i == 0 else
                                  ['sigma_background_empirical', 'blank_sigma_empirical', 'blank_flux_sigma']))
                if np.isfinite(v) and window(row) >= 0:
                    x.append(window(row) + OFFSETS[m]); y.append(v)
            ax.scatter(x, y, s=25, marker=MARKERS[m], color=COLORS[m], label=m)
            counts[str(i) + ':' + m] = len(x)
            count += len(x)
        if not count:
            empty(ax, 'No actual experiment summary supplied')
        image_axis(ax)
        if i == 0:
            ax.axhline(0, color='#333333', lw=.6)
            ax.axhline(.01, color='#777777', ls='--', lw=.7)
            ax.axhline(-.01, color='#777777', ls='--', lw=.7)
            ax.set_title('a  Artificial injection recovery')
            ax.set_ylabel('Reported response bias (mag)')
        else:
            ax.set_title('b  Real, uninjected blank background')
            ax.set_ylabel('Empirical flux scale (method units)')
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='upper center', ncol=3,
               bbox_to_anchor=(.5, .98), frameon=False)
    source_note(fig, 'Artificial injections are separate from real objects. Paired injected-minus-blank scatter is not total noise.\n'
                     'Dashed ±0.01 mag lines are reference limits; a small point estimate does not certify its confidence bound.')
    return save_figure(fig, products / 'INJECTION_AND_BACKGROUND', qa_dir, counts)


def summary_counts(result, final, comparison):
    counts = {}
    counts['actual_numeric_count'] = int(sum(np.isfinite(number(r, 'F_raw', 'flux_raw')) for r in final))
    derivations = {
        'calibration_pass_nonreference': sum(window(r) != 2 and calibration_pass(get(r, 'CAL_STATUS')) for r in final),
        'numerical_recovery_count': sum(yes(get(r, 'numerical_recovery')) for r in final),
        'measurable_count': sum(yes(get(r, 'measurement_valid')) for r in final),
        'identity_supported_count': sum(str(get(r, 'IDENTITY_STATUS')).upper() in ('ACCEPTED_LOCAL_POSITION', 'PASS', 'SUPPORTED') for r in final),
        'l1_count': sum(yes(get(r, 'L1_window', 'l1_status', 'L1')) for r in final)}
    for key, derived in derivations.items():
        counts[key] = result[key] if key in result else int(derived)
    counts['method_counts'] = []
    for m in METHODS:
        rows = [r for r in comparison if method(r) == m]
        counts['method_counts'].append({'method': m, 'slots': len(rows),
            'finite_flux': int(sum(np.isfinite(number(r, 'F_raw', 'flux_raw', 'comparison_flux_available', 'candidate_F_raw')) for r in rows)),
            'calibration_pass_nonreference': int(sum(window(r) != 2 and calibration_pass(get(r, 'CAL_STATUS')) for r in rows)),
            'numerical_recovery_count': int(sum(yes(get(r, 'numerical_recovery')) for r in rows))})
    return counts


def describe_reasons(value):
    if isinstance(value, dict):
        return '；'.join(str(k) + '：' + str(v) for k, v in value.items())
    if isinstance(value, list):
        return '；'.join(str(v) for v in value)
    return str(value or '见逐窗 failure_reasons；汇总未提供')


def readable_failures(result):
    labels = {
        'N_CONTROLS_BELOW_30': '共同有效控制星不足30颗',
        'FIXED_FOLD_TEST_LT5_OR_TRAIN_LT20': '固定留组的测试星不足5颗或训练星不足20颗',
        'GROUP_MEDIAN_UNAVAILABLE_OR_ABS_ABOVE_0.01': '组偏差缺少支持或超过0.01 mag',
        'SIGNIFICANT_BRIGHTNESS_OR_ADDITIVE_RESPONSE': '出现不能用单一乘法零点解释的响应',
        'JOINT_BOOTSTRAP_NOT_ALL_1000_DRAWS_COMPUTABLE': '1000次联合重采样未全部可计算',
        'TARGET_CONDITIONS_NOT_SUPPORTED': '控制/检查样本不能覆盖目标条件',
        'MATCHED_SPATIAL_BACKGROUND_ERROR_UNCERTIFIED': '匹配目标条件的真实背景误差未认证',
        'INDEPENDENT_INJECTION_BOUND_UNCERTIFIED': '独立注入恢复的响应上界未认证',
        'INJECTION_RESPONSE_BOUND_ABOVE_0.01': '人工注入的响应上界超过0.01 mag',
        'REAL_CHECK_TRANSFER_BOUND_UNCERTIFIED': '真实检查源的转移精度上界未认证',
        'REAL_CHECK_TRANSFER_BOUND_ABOVE_0.01': '真实检查源的转移上界超过0.01 mag',
        'POSITION_FORCED_BIAS_UNCERTIFIED': '固定位置的强制测量偏差未认证',
        'POSITION_OR_MODEL_SYSTEMATIC_BOUND_UNAVAILABLE': '位置或模型系统误差界不可得',
        'POSITION_MODEL_SYSTEMATIC_BOUND_ABOVE_0.01': '位置/模型系统误差界超过0.01 mag',
        'MEASUREMENT_PIXEL_SUPPORT_OR_ERROR_INVALID': '像素支持或测量误差无效',
        'IDENTITY_NOT_ACCEPTED': '目标共同位置身份未获支持'}
    reasons = result.get('key_failure_reasons')
    if not isinstance(reasons, list):
        return describe_reasons(reasons)
    counts = result.get('failure_reason_window_counts', {})
    output = []
    for reason in reasons[:6]:
        text = labels.get(str(reason), str(reason))
        if reason in counts:
            text += '（' + str(counts[reason]) + '窗）'
        output.append(text)
    if len(reasons) > 6:
        output.append('另' + str(len(reasons) - 6) + '类原因见逐窗结果')
    return '；'.join(output) if output else '未报告额外失败原因'


def latest_resource(root):
    """The live state ledger has precedence over the older RESULT.json copy."""
    state_path = root / 'state' / 'RESOURCE_LEDGER.json'
    resource = read_json(state_path)
    if resource:
        return resource, 'state/RESOURCE_LEDGER.json'
    alternate = root / 'state' / 'SESSION_RESOURCE.json'
    resource = read_json(alternate)
    return resource, 'state/SESSION_RESOURCE.json' if resource else 'NOT_PROVIDED'


def write_result(products, result, final, comparison, validation, qa):
    c = summary_counts(result, final, comparison)
    selected = result.get('selected_method', 'UNSELECTED')
    executed = result.get('execution_status', 'NOT_REPORTED')
    endpoint = result.get('endpoint', 'NOT_REPORTED')
    execution_wording = '本批测量已执行完成' if execution_complete(executed) else '执行未完整完成，不能作整体科学否证'
    decision = result.get('next20_decision', 'NOT_REPORTED')
    recovery = c['numerical_recovery_count']
    try:
        reached = int(recovery) >= 17
    except (TypeError, ValueError):
        reached = False
    rows = ['# S18-METHOD-v1.3 本批实际结果', '',
        '**全局选定方法：' + str(selected) + '；非参考校准通过 ' + str(c['calibration_pass_nonreference']) + '/20 窗；'
        '目标数值恢复 ' + str(recovery) + '/21 窗；17/21门槛：' + ('达到' if reached else '未达到') + '；'
        '扩样判定：' + str(decision) + '。**', '',
        '关键原因：' + readable_failures(result) + '。', '',
        '执行状态为 `' + str(executed) + '`（' + execution_wording + '），统计模块记录终点为 `' + str(endpoint) + '`。固定21窗中，实际保存有符号数值 '
        + str(c['actual_numeric_count']) + ' 窗，测量有效 ' + str(c['measurable_count']) + ' 窗，身份支持 '
        + str(c['identity_supported_count']) + ' 窗，L1通过 ' + str(c['l1_count']) + ' 窗。'
        + ('输入槽位检查发现未完成项，不能据此宣称科学方法被否证。' if validation['issues'] else
           '完整数值槽位已保留；局部失败以空值和具体原因表示。'), '',
        '全局选法依据：' + {
            'PREDECLARED_P1_PRIORITY_WHEN_FULL_BATCH_THRESHOLD_MET': 'P1达到全批门槛，依预注册优先级选择P1。',
            'ONLY_A2_MET_FULL_BATCH_THRESHOLD': '只有A2达到全批门槛，全部21窗统一使用A2。',
            'DIAGNOSTIC_ONLY_PASS_COUNT_THEN_COMMON_INTERSECTION_OOF_SCATTER_THEN_P1': '两种生产候选均未达全批门槛；依通过窗口数、共同对象交集的折外散布、P1优先级顺序选出诊断方法，不逐窗拼接。'
        }.get(str(result.get('selection_reason')), str(result.get('selection_reason', '依据控制星与检查/注入结果按正文预注册规则选定，不逐窗拼接。'))) + '', '',
        '|方法|固定槽位|实际flux数值|非参考校准通过|数值恢复|',
        '|---|---:|---:|---:|---:|']
    for r in c['method_counts']:
        rows.append('|{method}|{slots}/21|{finite_flux}|{calibration_pass_nonreference}/20|{numerical_recovery_count}/21|'.format(**r))
    rows.extend(['', 'A0是已经执行完成并直接复用的AUTO基线，未重跑，不能记作本批“未执行”；其中候选flux仍保留候选身份。A1/A2/P1为新实际测量。跨方法绝对通量仅在已有单位桥接支持下可比。'
        '配对改进与未改进窗口见 METHOD_PAIRED_COMPARISON.csv；共同对象交集和全部固定候选的可用性均须保留。', '',
        '误差：逐窗提供形式误差、真实空位经验背景尺度、零点分量和已估计的位置/模型系统界；'
        '已重叠的误差不重复相加。共同var2的校准协方差保存在 CALIBRATION_COVARIANCE 产品。'
        '未知共享曝光、局部源泊松噪声或模型项未完成认证时，完整总误差和跨图总协方差保持UNKNOWN，不能由图上的误差棒宣称已验证。', '',
        '时间与解释：21图沿用TIME_UNKNOWN，图横轴为图像ID；不连接成真实时间演化，不计算周期、Fvar、DRW、SCI p3或真实变光显著性。'
        '强制测量不是检出，也不是AGN/训练标签。本批不训练，NEXT20只作判定，未自动执行下一批。', ''])
    resource, resource_source = latest_resource(products.parent)
    if resource:
        selected_fields = []
        for aliases, label in ((('new_cpu_used_s', 'new_cpu_seconds', 'cpu_seconds'), '新增CPU秒'),
                (('wall_used_s', 'wall_seconds'), '墙钟秒'),
                (('new_peak_rss_bytes', 'peak_rss_bytes'), '峰值RSS字节'),
                (('new_original_pixel_bytes', 'new_original_read_bytes'), '本批新增原图读取字节')):
            value = get(resource, *aliases)
            if value is not None:
                selected_fields.append(label + '=' + str(value))
        historical = number(resource, 'historical_original_pixel_bytes')
        new_pixels = number(resource, 'new_original_pixel_bytes', 'new_original_read_bytes')
        if np.isfinite(historical) and np.isfinite(new_pixels):
            selected_fields.append('累计原图读取字节=' + str(int(historical + new_pixels)))
        rows.append('实际资源（最新' + resource_source + '，截至检查点 `' + str(resource.get('last_checkpoint', '未注明')) + '`）：'
                    + ('；'.join(selected_fields) if selected_fields else '见随包原始账本') + '。'
                    '最终进程退出账本可能晚于本包生成；历史用量没有归零。')
    else:
        rows.append('实际资源：运行器资源账本尚未提供；不能宣称资源验收通过。历史原图读取仍为1,210,786,783字节加本批实际新增量。')
    rows.extend(['', '结果包包含本说明、84行方法比较、21行最终值、逐窗指标、控制/检查源、位置解、误差/协方差、真实结果图和复算脚本。'
        '下载历史H仍为UNKNOWN；压缩包仅在服务器生成，未将H归零，也未擅自传输。'])
    if validation['issues']:
        rows.extend(['', '交付缺项：' + '；'.join(validation['issues']) + '。'])
    unaudited = sum(any(a.get(k) != 'PASS' for k in ('alignment', 'pdf_text', 'pdf_collisions')) for a in qa)
    if unaudited:
        rows.extend(['', '图形说明：实际数据图已生成；部分出版级自动审图工具不可用或需复核，详见FIGURE_QA.json，不据此声称出版验收通过。'])
    (products / 'RESULT.md').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    return c


def validate_slots(final, comparison, result):
    issues = []
    expected = {(w, m) for w in range(21) for m in METHODS}
    actual = [(window(r), method(r)) for r in comparison]
    if len(actual) != 84 or set(actual) != expected:
        issues.append('方法对照并非完整且唯一的21×4槽位')
    final_w = [window(r) for r in final]
    if len(final_w) != 21 or set(final_w) != set(range(21)):
        issues.append('最终表并非完整且唯一的21窗')
    chosen = result.get('selected_method')
    if chosen not in ('A2', 'P1'):
        issues.append('未提供合法的全局A2/P1选择')
    else:
        present = {method(r) for r in final if method(r)}
        if present and present != {chosen}:
            issues.append('最终表方法与全局选择不一致')
    return {'issues': issues, 'comparison_rows': len(comparison), 'final_rows': len(final),
            'status': 'PASS' if not issues else 'INCOMPLETE_DELIVERY'}


def compact_package(run_root, products):
    archive = run_root / (run_root.name + '_results.zip')
    paths = []
    # Only product trees and explicit code/spec provenance; never pixel input trees.
    blocked_parts = {'models', 'cache', 'tmp', 'mplconfig', 'config', '__pycache__',
                     '_statistics_synthetic_validation_NOT_SCIENCE'}
    for path in sorted(products.rglob('*')):
        if path.is_file() and not path.is_symlink() and not blocked_parts.intersection(path.relative_to(run_root).parts) and path.suffix.lower() in ('.csv', '.json', '.md', '.txt', '.npy', '.npz', '.png', '.pdf', '.svg'):
            paths.append(path)
    for path in sorted(run_root.iterdir()):
        if path.is_file() and not path.is_symlink() and (path.suffix == '.py' or path.name.startswith(('00_', '01_', '02_', '03_')) or path.name.endswith('_interface.md')):
            paths.append(path)
    baseline = run_root / 'baseline'
    if baseline.is_dir():
        for path in sorted(baseline.iterdir()):
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in ('.csv', '.json', '.md', '.txt'):
                paths.append(path)
    for name in ('RESOURCE_LEDGER.json', 'SESSION_RESOURCE.json', 'INPUT_MANIFEST.json', 'INPUT_PROVENANCE.json',
                 'EXECUTION_STATE.json', 'STOP.json', 'statistics_inputs.pkl.gz'):
        path = run_root / 'state' / name
        if path.is_file() and not path.is_symlink():
            paths.append(path)
    state_dir = run_root / 'state'
    if state_dir.is_dir():
        for pattern in ('window??_prepared.json', 'window??_completed.json', 'window??_*error.json'):
            paths.extend(p for p in sorted(state_dir.glob(pattern)) if p.is_file() and not p.is_symlink())
    # Only this unique science run's textual logs, never browser/login profiles.
    log_dir = run_root / 'logs'
    if log_dir.is_dir():
        for path in sorted(log_dir.iterdir()):
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in ('.log', '.txt'):
                paths.append(path)
    paths = sorted(set(paths))
    # Individual large arrays are refused rather than silently omitted.
    if sum(p.stat().st_size for p in paths) > 256 * 1024 * 1024:
        raise RuntimeError('Compact result source set exceeds 256 MiB; inspect products without copying pixel caches.')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in paths:
            zf.write(path, path.relative_to(run_root).as_posix())
    size = archive.stat().st_size
    if size > MAX_PACKAGE:
        raise RuntimeError('Result archive exceeds 50 MiB; retained server-local, not transferred: ' + str(size))
    return {'path': str(archive), 'bytes': size, 'files': len(paths),
            'included_paths': [p.relative_to(run_root).as_posix() for p in paths],
            'transfer_status': 'NOT_TRANSFERRED_H_UNKNOWN'}


def build_delivery(run_root, package=True, qa_dir=None):
    root = Path(run_root).resolve()
    products = root / 'products'
    products.mkdir(exist_ok=True)
    qa_dir = discover_qa(qa_dir)
    comparison = read_csv(products / 'SOURCE18_METHOD_COMPARISON.csv')
    final = read_csv(products / 'SOURCE18_FINAL.csv')
    metrics = read_csv(products / 'METHOD_WINDOW_METRICS.csv')
    controls = read_csv(products / 'CONTROL_CHECK_MEASUREMENTS.csv')
    noise = read_csv(products / 'NOISE_TRANSFER.csv')
    paired = read_csv(products / 'METHOD_PAIRED_COMPARISON.csv')
    result = read_json(products / 'RESULT.json')
    validation = validate_slots(final, comparison, result)
    for prefix in ('01_', '02_', '03_'):
        if not any(p.is_file() for p in root.glob(prefix + '*')):
            validation['issues'].append('压缩包缺少原始规范/Pro分析文件前缀' + prefix)
    for name in ('SOURCE18_CALIBRATED.csv', 'CONTROL_MEASUREMENTS.csv', 'WINDOW_CALIBRATION.csv', 'CONTROL_SELECTION.json'):
        if not (root / 'baseline' / name).is_file():
            validation['issues'].append('缺少只读A0基线' + name)
    validation['status'] = 'PASS' if not validation['issues'] else 'INCOMPLETE_DELIVERY'
    qa = [draw_method_comparison(products, metrics, paired, qa_dir),
          draw_target(products, final, result, qa_dir),
          draw_residuals(products, controls, qa_dir),
          draw_noise(products, noise, qa_dir)]
    dump(products / 'FIGURE_QA.json', qa)
    counts = write_result(products, result, final, comparison, validation, qa)
    notes = """# Figure provenance and interpretation

All figures were rendered from actual numerical CSV products by delivery_v13.py using Python/Matplotlib. Missing values remain missing; no mock data, interpolation, smoothed light curve, or manufactured error bars were created. This is a scientific report export, not a claim of journal submission readiness.

METHOD_COMPARISON: each point is one method/image scalar. The 0.03 mag scatter and 0.005 mag joint SE bounds are unchanged. A0 is read-only prior evidence. Scatter and SE are different components of the same calibration question. Reference var2 is excluded from the non-reference success comparison.

SOURCE18_RESULT: panel a contains actual signed raw flux with available formal errors, in selected-method native units; panel b contains reported calibrated or explicitly diagnostic values. The panels have distinct units and different error availability. Unknown total errors are not fabricated. All 21 image slots remain in the tables; absent points are missing, not zero. Image ID is not time and no connecting line suggests temporal evolution.

CONTROL_RESIDUAL_DIAGNOSTICS: all available finite held-out control residuals are plotted against supplied old geometry, new local background and brightness provenance. Training-fold repeats are excluded by fold identity, not by residual magnitude. Missing covariates are disclosed. Unit/covariate-dependent availability is preserved in FIGURE_QA.json. No new correlations or causal claims are computed here.

INJECTION_AND_BACKGROUND: artificial injection bias and real uninjected blank response are shown in distinct panels. Artificial injections are not new stars or detections. The ±0.01 mag reference lines do not replace confidence-bound tests. Paired injected-minus-blank noise is not substituted for full real noise.

The four figures use a stable A0/A1/A2/P1 palette and shapes, fixed final dimensions and readable editable text. Native plot-area geometry is recorded from the final rendered axes. Skill alignment/PDF/glyph audits run only if their existing tools and dependencies are available; absent audits are marked NOT_AUDITABLE. Human panel review is a separate task and is not fabricated by this generator. No scientific acceptance status is inferred from a plot.
"""
    (products / 'FIGURE_NOTES.md').write_text(notes, encoding='utf-8')
    manifest = {'task': 'S18-METHOD-v1.3', 'input_validation': validation,
        'counts': counts, 'plots': [q['stem'] for q in qa], 'download_history_H': 'UNKNOWN',
        'transfer_status': 'NOT_TRANSFERRED_H_UNKNOWN', 'hashes_recomputed': False}
    current_resource, resource_source = latest_resource(root)
    dump(products / 'DELIVERY_RESOURCE_SNAPSHOT.json', {'source': resource_source,
        'snapshot_unix': time.time(), 'ledger': current_resource,
        'scope': 'Latest runner checkpoint before compression; process-exit ledger may be newer. RESULT.json embedded resource copy not authoritative.'})
    dump(products / 'DELIVERY_MANIFEST.json', manifest)
    if package:
        manifest['archive'] = compact_package(root, products)
        # External receipt intentionally follows package creation and is not a hash audit.
        dump(root / 'DELIVERY_RECEIPT.json', manifest['archive'])
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_root')
    parser.add_argument('--no-package', action='store_true')
    parser.add_argument('--qa-dir')
    args = parser.parse_args()
    result = build_delivery(args.run_root, package=not args.no_package, qa_dir=args.qa_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
