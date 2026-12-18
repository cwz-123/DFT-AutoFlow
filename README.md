# DFT-AutoFlow

**VASP 跑完了，可以接着算态密度吗？** 这个中文 Codex Skill 帮你把调度状态、电子收敛、末步受力和结构证据放到一起检查，再决定下一步。

![从调度状态到结构复核的检查流程](flow.svg)

## 三分钟上手

将下面一句话发给 Codex，安装后在新会话中调用。

> 请从 https://github.com/cwz-123/DFT-AutoFlow 安装 skills/vasp-workflow，保留完整目录。

也可以把本仓库的 [vasp-workflow](skills/vasp-workflow) 文件夹复制到个人技能目录 ~/.agents/skills/ 下。检查脚本只需 Python 3.10+ 标准库。实际计算需自备 VASP 授权、赝势和计算资源。

**第一次使用，先做只读检查**

> 用 $vasp-workflow 检查 relax 目录。力目标 0.01 eV/Å，告诉我最近五步最大力、受力最大的原子和还缺什么证据。暂不提交。

**需要接力时，写清预算**

> 用 $vasp-workflow 规划有序 Li₆PS₅Cl 体相弛豫、静态自洽和 DOS。总预算 200 核时，每次最多 56 核、2 小时，同类故障最多试一次。先给我看计划。

## 可直接运行的检查

在仓库根目录运行。第一行用合成数据离线测试，后两行需要自己的计算文件。请将示例调度参数替换为实际记录。

~~~bash
python -m unittest -v
python skills/vasp-workflow/scripts/audit.py hash ./relax
python skills/vasp-workflow/scripts/audit.py relax ./relax --state COMPLETED --exit-code 0:0 --force 0.01
~~~

|输出|含义|下一步|
|---|---|---|
|WAIT|还在运行或排队|只监控|
|REVIEW|调度或输出证据不足，或力未达标|检查 issues 或 reason|
|CHECK_STRUCTURE|常规弛豫初筛通过|对照 XML、CONTCAR 与结构约束|

例如末步最大力 0.032 eV/Å，目标 0.01 eV/Å，即使退出码是 0:0，仍返回 REVIEW。脚本按每个原子三维力的模取最大值，原子序号从 1 开始。初筛通过退出 0，等待或复核退出 1，输入错误退出 2。

## 计算路线

~~~mermaid
flowchart LR
 A[体相弛豫] --> B[静态自洽]
 B --> C[能带 / DOS / 电荷]
 A --> D[缺陷构型]
 D --> E[局部电子态]
 D --> F[端点与 NEB]
 A --> G[弹性与稳定性]
 G --> H[热学估算]
 F --> I[迁移构型标注]
 J[热轨迹与应变采样] --> I
 I --> K[机器学习势验证]
~~~

- [Slurm 接力手册](skills/vasp-workflow/references/slurm.md) · 挂起提交、唯一登记、核时预算、故障分流。
- [物性检查表](skills/vasp-workflow/references/materials.md) · 从 104 原子体相到缺陷、弹性和迁移。
- [Skill 主入口](skills/vasp-workflow/SKILL.md) · 每轮判断和汇报方式。

**当前版本 0.1** 提供输入指纹、常规弛豫 OUTCAR 初筛和 Agent 操作指南。hash 模式要求 INCAR、POSCAR、POTCAR、KPOINTS 和 run.sh。脚本不联网、不提交作业。远程操作与定时接力依赖宿主工具和用户授权。专用物性模块是检查指南。测试使用合成片段，尚未完成跨集群实测。

## 设计参考

阅读了以下项目的对应版本，按材料计算中的验收需求独立编写脚本。

|项目与版本|借鉴思路|本项目的处理|
|---|---|---|
|[DFT_Skills](https://github.com/FonaTech/DFT_Skills/tree/4e83be8d4aacf6285ef5b223df43c5adb6fd1f6f) · MIT|目录和队列联合监控|分开报告调度终态和结构复核|
|[dft-autopilot-mcp](https://github.com/The66user/dft-autopilot-mcp/tree/8a2e59cbebf117fbd4d2e9e4182a227c72e74eb3) · Apache-2.0|SSH 与 Slurm 状态查询|保留已有集群环境，按作业号和目录核对|
|[Deep-Matter-Chem-Skills](https://github.com/SFETNI/Deep-Matter-Chem-Skills/tree/10b807d34f423646df05325fa3f3fda5eb1f4d58) · MIT|高通量依赖管理与超时恢复|增加重试上限与物性验收条件|

## 参与改进

欢迎提交脱敏的最小复现片段、VASP 版本和期望判断。请勿上传账号、密钥、授权文件、POTCAR 或未公开研究数据。

[MIT 许可证](LICENSE)
