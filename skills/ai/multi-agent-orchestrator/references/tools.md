# 可选辅助工具

Python 3.9+ 标准库。以技能根目录为当前路径，或将脚本名改为绝对路径。脚本不自动运行、不监听、不访问网络。没有可用 Python 时按复盘规则手动评估并注明未运行。运行前核对脚本和授权。

- [匿名事件记录](../scripts/experience_log.py)：仅在获准持久化后，由主控单写入已核对的专用 JSONL 路径，禁止放凭据、个人标识、原始日志。参数为文件、匿名任务 ID、根因代号、状态、证据级别。示例：python -B scripts/experience_log.py events.jsonl t01 wrong-path retry B。状态可选 success、failed、retry、blocked、partial、corrected、missed、rework。相同任务固定 ID。仅实测成功用 success A。其他细节默认保留于本次任务，不跨会话自动读取。
- [重复根因统计](../scripts/skill_analyzer.py)：python -B scripts/skill_analyzer.py events.jsonl。按代号统计独立任务和有实测成功记录的任务数。主控另行核对证据、已有技能和评分；不要由计数自动建技能。
- [结构检查](../scripts/skill_validator.py)：python -B scripts/skill_validator.py。校验本包元数据、相对链接和脚本语法，不证明模型会自动触发。
- [实测对照汇总](../scripts/skill_eval.py)：python -B scripts/skill_eval.py paired.json。输入非空 JSON 数组，每行对象包含唯一 id、before 和 after（基线和候选是否通过任务验收）、expected_trigger 和 actual_trigger（预期和实测候选触发），后四项必须为布尔值。输出通过数、误触、漏触和回退数。只统计已有结果，不执行真实任务。
- [场景集](../evals/cases.json)：逐条在独立会话使用 prompt，按 check 验收，观察是否符合 expected_trigger；勿将预期误当实测。
