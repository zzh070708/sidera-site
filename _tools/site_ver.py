# -*- coding: utf-8 -*-
"""被验代码自己的版本号——探针不许写死它。

写死旧版本字面量的后果：每次 bump 版本后，所有真机门禁都会因为 `versionIsNew`
这一条假红，而假红会把真缺陷淹在噪声里。版本号只应有一个来源：app.js 里的
`window.__SIDERA_VER__`。
"""
import os
import re


def from_disk(root):
    """root = 站点根目录（app.js 所在处）。取不到就抛，不做静默兜底。"""
    path = os.path.join(root, 'app.js')
    with open(path, encoding='utf-8') as f:
        m = re.search(r"__SIDERA_VER__\s*=\s*'([^']+)'", f.read())
    if not m:
        raise RuntimeError('%s 里找不到 window.__SIDERA_VER__，探针无法自证版本' % path)
    return m.group(1)
