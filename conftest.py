# -*- coding: utf-8 -*-
"""pytest 根配置：使 core/ 源模块目录可被 tests/ 直接 import。

配合 pyproject.toml 的 `pythonpath = ["core"]`，测试无需各自插入 sys.path。
"""