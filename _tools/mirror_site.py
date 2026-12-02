#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把源码目录镜像成部署包（会话工作区内的 SIDERA_site），并逐文件 md5 复核。
只放运行所需：index.html / app.js / core / data / vendor / assets（含 textures/4k）。
排除：_tools _shots（取证工具不外发）、assets/textures/gen（仅 file:// 通道用，https 走 4k）、
根目录散图与 .bat。镜像规则写成代码而不是人记，是因为「包里混进取证脚本 / 漏进新文件」
这类错误在部署回执里看不出来，只有线上真的坏了才发现。"""
import hashlib
import os
import shutil
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.environ.get('DST') or os.path.join(
    os.path.expanduser('~'), 'Documents', 'Qoder', '2026-11-07', '7fe1e836', 'SIDERA_site')
ROOT_FILES = ['index.html', 'app.js']
ROOT_DIRS = ['core', 'data', 'vendor', 'assets']
SKIP_NAMES = {'_tools', '_shots', 'gen', 'media', 'node_modules', '__pycache__'}
SKIP_EXT = {'.bat', '.ps1', '.py', '.out', '.log', '.md', '.zip', '.jpg', '.png'}


def keep(rel):
    parts = rel.replace('\\', '/').split('/')
    if any(p in SKIP_NAMES for p in parts[:-1]):
        return False
    return True


def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def plan():
    out = []
    for name in ROOT_FILES:
        p = os.path.join(SRC, name)
        if os.path.isfile(p):
            out.append(name)
    for d in ROOT_DIRS:
        base = os.path.join(SRC, d)
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if x not in SKIP_NAMES]
            for fn in files:
                rel = os.path.relpath(os.path.join(root, fn), SRC).replace('\\', '/')
                if not keep(rel):
                    continue
                if os.path.splitext(fn)[1].lower() in SKIP_EXT and not rel.startswith('assets/'):
                    continue
                out.append(rel)
    return sorted(out)


def main():
    if not os.path.isdir(DST):
        raise SystemExit('FAIL 目标目录不存在：%s' % DST)
    want = plan()
    copied = identical = 0
    for rel in want:
        s, t = os.path.join(SRC, rel), os.path.join(DST, rel)
        if os.path.exists(t) and md5(s) == md5(t):
            identical += 1
            continue
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copy2(s, t)
        copied += 1
    have = set()
    for root, dirs, files in os.walk(DST):
        for fn in files:
            have.add(os.path.relpath(os.path.join(root, fn), DST).replace('\\', '/'))
    orphans = sorted(have - set(want))
    missing = sorted(set(want) - have)
    bad = []
    for rel in want:
        s, t = os.path.join(SRC, rel), os.path.join(DST, rel)
        if not os.path.exists(t) or md5(s) != md5(t):
            bad.append(rel)
    print('MIRROR 计划 %d 文件：新拷 %d / 原已一致 %d' % (len(want), copied, identical))
    print('md5 复核不符：%s' % (bad or '无'))
    print('包内缺失：%s' % (missing or '无'))
    print('包内多余（源码已无此文件，会被当成旧版一起发出去）：%s' % (orphans or '无'))
    total = sum(os.path.getsize(os.path.join(DST, r)) for r in want if os.path.exists(os.path.join(DST, r)))
    print('包体 %.1f MB / %d 文件' % (total / 1048576.0, len(want)))
    if bad or missing or orphans:
        sys.exit(1)


main()
