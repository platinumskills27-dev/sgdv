# 现场联合测试

从工程根目录运行 `python -B -m tests.field.calibrate`。该命令接受[人工标定](../../algorithm/README.md)的参数，求解后调用[验证工具](../validation/README.md)，在本次运行的 `review/` 中生成页面。独立复核请使用 `python -B -m tests.validation` 并指定新的验证目录。标记输入由[管理工具](../../management/README.md)提供。
